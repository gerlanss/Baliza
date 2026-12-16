"""Run cumulative, black-box HTTP acceptance checks against one local instance."""

import argparse
import csv
import io
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)


class Failure(Exception):
    """A diagnostic that contains no server data, credentials or cookies."""


def require(condition, message):
    if not condition:
        raise Failure(message)


def local_url(value):
    try:
        url = urlsplit(value)
        if (
            url.scheme == "http"
            and url.hostname in {"127.0.0.1", "localhost", "::1"}
            and url.port
            and url.path in {"", "/"}
            and not (url.username or url.password or url.query or url.fragment)
        ):
            host = "[::1]" if url.hostname == "::1" else "127.0.0.1"
            return f"http://{host}:{url.port}"
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected http://127.0.0.1:PORT")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def integer(value):
    return type(value) is int


def check_fields(obj, **expected):
    require(isinstance(obj, dict), "expected a JSON object")
    for key, value in expected.items():
        require(key in obj, f"missing {key}")
        require(type(obj[key]) is type(value) and obj[key] == value, f"incorrect {key}")
    return obj


def identified(obj):
    check_fields(obj)
    require(integer(obj.get("id")) and obj["id"] > 0, "expected positive integer id")
    return obj


def no_credentials(value):
    if isinstance(value, list):
        for item in value:
            no_credentials(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            label = key.lower().replace("_", "").replace("-", "")
            require(label not in {
                "password", "passwordhash", "token", "sessiontoken", "sessionid",
                "resettoken", "recoverytoken", "accesstoken",
            } or item is None, "credentials exposed in JSON")
            no_credentials(item)


def account():
    return dict(email=f"vet-{secrets.token_hex(8)}@example.test",
                password=f"Vet7!{secrets.token_hex(8)}")


class Client:
    def __init__(self, url):
        self.url = url
        self.cookies = CookieJar()
        self.http = build_opener(
            ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(self.cookies)
        )

    def clone(self):
        other = Client(self.url)
        for cookie in self.cookies:
            other.cookies.set_cookie(copy(cookie))
        return other

    def request(self, method, path, data=None, *, reject=False, download=False):
        headers = {"Accept": "text/csv" if download else "application/json"}
        payload = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(data).encode()
        request = Request(self.url + "/api/" + path, payload, headers, method=method)
        try:
            response = self.http.open(request, timeout=5)
        except HTTPError as error:
            response = error
        endpoint = path.split("?", 1)[0].split("/", 1)[0]
        with response:
            # A racing checkout may win or lose. Validate either outcome fully.
            if reject is None:
                reject = response.status // 100 == 4
            expected = 4 if reject else 2
            require(
                response.status // 100 == expected,
                f"{method} /{endpoint} expected {expected}xx, got {response.status}",
            )
            body = response.read(2_000_001)
        require(len(body) <= 2_000_000, "response exceeded 2 MB")
        if download:
            return body.decode("utf-8-sig")
        try:
            value = json.loads(body)
        except (ValueError, UnicodeError):
            raise Failure(f"{method} /{endpoint} response was not JSON") from None
        no_credentials(value)
        if reject:
            require(isinstance(value, dict) and isinstance(value.get("error"), str)
                    and value["error"].strip(), f"/{endpoint} missing error message")
        else:
            require(not isinstance(value, dict) or not value.get("error"),
                    f"/{endpoint} returned error with success status")
        return value

    def get(self, path, *, reject=False):
        return self.request("GET", path, reject=reject)

    def post(self, path, **data):
        return self.request("POST", path, data)

    def deny(self, path, **data):
        return self.request("POST", path, data, reject=True)

    def create(self, path, **data):
        return identified(self.post(path, **data))["id"]

    def rows(self, path):
        rows = self.get(path)
        require(isinstance(rows, list), f"/{path.split('?')[0]} expected array")
        ids = {identified(row)["id"] for row in rows}
        require(len(ids) == len(rows), "duplicate ids in collection")
        return rows

    def row(self, path, key, **expected):
        for row in self.rows(path):
            if row["id"] == key:
                return check_fields(row, **expected)
        raise Failure(f"record missing from /{path}")

    def branch(self):
        branches = self.rows("branches")
        require(bool(branches), "missing initial branch")
        return branches[0]["id"]

    def customer(self, phone=None):
        phone = phone or f"55501{secrets.randbelow(100000):05d}"
        return self.create("clients", name="Sky Morgan", phone=phone)

    def pet(self):
        return self.create("pets", client_id=self.customer(), name="Milo", species="Cat")

    def product(self, branch, name="Kibble", price=1234, stock=5):
        return self.create("products", branch_id=branch, name=name, price=price, stock=stock)

    def sell(self, customer, product, qty=1, method="card", **options):
        return self.create("sales", client_id=customer, product_id=product,
                           qty=qty, method=method, **options)

    def refund(self, sale, **options):
        self.post(f"sales/{sale}/refund", **options)

    def report(self, branch=None, **expected):
        path = "reports" if branch is None else f"reports?branch_id={branch}"
        return check_fields(self.get(path), **expected)


def owner(url):
    client = Client(url)
    client.post("signup", company="Elm Veterinary " + secrets.token_hex(5), **account())
    return client


def clinic(url):
    user = owner(url)
    branch = user.branch()
    return user, branch, user.customer(), user.product(branch)


def staff(url):
    boss = owner(url)
    creds = account()
    boss.create("staff", role="staff", **creds)
    worker = Client(url)
    worker.post("login", **creds)
    check_fields(worker.get("me"), email=creds["email"], role="staff")
    return boss, worker


def slot(pet, branch, time="10:00", duration=30, vet="Dr Reed"):
    return dict(pet_id=pet, branch_id=branch, vet=vet,
                start="2035-06-12T" + time, duration=duration)


def service(customer, branch, price=500, qty=2, method="cash"):
    return dict(client_id=customer, branch_id=branch, service="Exam",
                price=price, qty=qty, method=method)


CASES = []


def case(phase, name):
    def register(test):
        CASES.append((phase, name, test))
        return test

    return register


@case(1, "Public health endpoint")
def health(url):
    require(Client(url).get("health") is not None, "empty health response")


@case(1, "Demo owner signs in to a populated clinic")
def demo(url):
    user = Client(url)
    user.post("login", email="demo@pawline.test", password="Demo-2026!")
    check_fields(user.get("me"), role="owner", email="demo@pawline.test")
    user.branch()
    require(user.rows("clients") and user.rows("pets"), "missing demo clients or pets")


@case(1, "Anonymous reads and writes are blocked")
def anonymous(url):
    guest = Client(url)
    for path in ("me", "clients", "staff", "sales", "reports", "audit"):
        guest.get(path, reject=True)
    guest.deny("clients", name="Guest", phone="5550100100")


@case(1, "Signup opens an HttpOnly owner session and initial branch")
def signup(url):
    user, creds = Client(url), account()
    user.post("signup", company="Lime Clinic", **creds)
    check_fields(user.get("me"), role="owner", email=creds["email"], company="Lime Clinic")
    require(any(any(key.lower() == "httponly" for key in cookie._rest)
                for cookie in user.cookies), "no HttpOnly cookie")
    branches = user.rows("branches")
    require(len(branches) == 1 and branches[0].get("name"), "expected one named branch")


@case(1, "Duplicate email and short password are rejected")
def bad_signup(url):
    creds = account()
    Client(url).post("signup", company="North", **creds)
    guest = Client(url)
    guest.deny("signup", company="South", **creds)
    guest.deny("signup", company="West", email=account()["email"], password="Abcd1!x")
    guest.get("me", reject=True)


@case(1, "Logout revokes the session and valid credentials restore access")
def relogin(url):
    user, creds = Client(url), account()
    user.post("signup", company="West", **creds)
    prior = user.clone()
    user.post("logout")
    prior.get("me", reject=True)
    user.get("me", reject=True)
    user.deny("login", email=creds["email"], password="WrongPassword1!")
    user.get("me", reject=True)
    user.post("login", **creds)
    check_fields(user.get("me"), role="owner", company="West", email=creds["email"])


@case(1, "Reset keeps the token private and rejects an invalid recovery")
def reset(url):
    creds = account()
    Client(url).post("signup", company="Hill", **creds)
    guest = Client(url)
    guest.post("reset", email=creds["email"])
    guest.deny("recover", token=secrets.token_hex(32), password=account()["password"])
    guest.post("login", **creds)
    check_fields(guest.get("me"), email=creds["email"])


@case(1, "Owner creates branches and lists staff without passwords")
def administration(url):
    boss = owner(url)
    second = boss.create("branches", name="Seaside")
    boss.row("branches", second, name="Seaside")
    require(len(boss.rows("branches")) == 2, "branch count incorrect")
    creds = account()
    member = boss.create("staff", role="staff", **creds)
    boss.row("staff", member, email=creds["email"], role="staff")
    boss.deny("staff", role="owner", **account())


@case(1, "Staff can manage customers, inventory and sales")
def staff_operations(url):
    boss, worker = staff(url)
    customer = worker.customer()
    product = worker.product(boss.branch())
    sale = worker.sell(customer, product)
    boss.row("sales", sale, total=1234, status="paid")
    boss.row("products", product, stock=4)


@case(1, "Staff cannot create branches, invite staff or read reports")
def staff_limits(url):
    boss, worker = staff(url)
    worker.deny("branches", name="Unapproved")
    worker.deny("staff", role="staff", **account())
    worker.get("reports", reject=True)
    require(len(boss.rows("branches")) == 1, "forbidden branch persisted")


@case(1, "Client, pet and visit history persist with their links")
def history(url):
    user = owner(url)
    customer = user.customer(phone="5550100145")
    user.row("clients", customer, name="Sky Morgan", phone="5550100145")
    pet = user.create("pets", client_id=customer, name="Milo", species="Cat")
    user.row("pets", pet, client_id=customer, name="Milo", species="Cat")
    for text in ("Visit 1: annual exam", "Visit 2: follow-up & grooming"):
        note = user.create("notes", pet_id=pet, text=text)
        user.row("notes", note, pet_id=pet, text=text)
    require(len(user.rows("notes")) == 2, "history entry overwritten")


@case(1, "Malformed inputs cannot create records")
def malformed(url):
    user = owner(url)
    user.deny("clients", phone="5550100001")
    user.deny("pets", client_id=-1, name="Milo", species="Cat")
    user.deny("notes", pet_id=0, text="Orphaned")
    user.request("POST", "clients", ["wrong"], reject=True)
    require(not any(user.rows(p) for p in ("clients", "pets", "notes")), "invalid data persisted")


@case(1, "Tenant clinical data stays private and rejects foreign links")
def clinical_isolation(url):
    a, b = owner(url), owner(url)
    customer = a.customer()
    pet = a.create("pets", client_id=customer, name="Milo", species="Cat")
    a.create("notes", pet_id=pet, text="Private record")
    for path in ("clients", "pets", "notes"):
        require(not b.rows(path), f"foreign {path} visible")
    b.deny("pets", client_id=customer, name="Luna", species="Dog")
    b.deny("notes", pet_id=pet, text="Foreign note")
    b.deny("appointments", **slot(pet, b.branch()))
    require(len(a.rows("notes")) == 1, "foreign note persisted")


@case(1, "Appointments permit adjacent starts and ends")
def adjacent(url):
    user = owner(url)
    pet, branch = user.pet(), user.branch()
    for time in ("10:00", "09:30", "10:30"):
        data = slot(pet, branch, time)
        key = user.create("appointments", **data)
        user.row("appointments", key, status="booked", **data)
    require(len(user.rows("appointments")) == 3, "adjacent slots missing")


@case(1, "The same vet cannot overlap, contain or duplicate a booking")
def conflict(url):
    user = owner(url)
    branch, pet = user.branch(), user.pet()
    user.create("appointments", **slot(pet, branch))
    for time, duration in (("09:45", 30), ("10:15", 30), ("10:00", 30),
                           ("09:30", 90), ("10:05", 10)):
        user.deny("appointments", **slot(pet, branch, time, duration))
    require(len(user.rows("appointments")) == 1, "overlapping booking persisted")


@case(1, "Vet and branch each scope the schedule")
def schedule_scope(url):
    user = owner(url)
    branch = user.branch()
    other = user.create("branches", name="Second")
    user.create("appointments", **slot(user.pet(), branch))
    user.create("appointments", **slot(user.pet(), branch, vet="Dr Cook"))
    user.create("appointments", **slot(user.pet(), other))
    require(len(user.rows("appointments")) == 3, "parallel slots missing")


@case(1, "Cancellation retains history and releases the slot")
def cancelled(url):
    user = owner(url)
    data = slot(user.pet(), user.branch())
    key = user.create("appointments", **data)
    user.post(f"appointments/{key}/cancel")
    new = user.create("appointments", **data)
    user.row("appointments", key, status="cancelled")
    user.row("appointments", new, status="booked")


@case(1, "Schedule rejects invalid time and nonpositive duration")
def invalid_slots(url):
    user = owner(url)
    pet, branch = user.pet(), user.branch()
    user.deny("appointments", **slot(pet, branch, "25:61"))
    user.deny("appointments", **slot(pet, branch, duration=0))
    user.deny("appointments", **slot(pet, branch, duration=-10))
    require(not user.rows("appointments"), "invalid booking persisted")


@case(1, "Product creation and signed adjustments reach exactly zero")
def stock(url):
    user = owner(url)
    branch = user.branch()
    key = user.product(branch, stock=0)
    user.row("products", key, name="Kibble", branch_id=branch, price=1234, stock=0)
    for delta, balance in ((7, 7), (-2, 5), (-5, 0)):
        user.post("stock", product_id=key, delta=delta)
        user.row("products", key, stock=balance)


@case(1, "Stock rejects underflow, zero and non-integer deltas")
def bad_stock(url):
    user = owner(url)
    key = user.product(user.branch())
    for delta in (-6, 0, 0.5, True):
        user.deny("stock", product_id=key, delta=delta)
    user.row("products", key, stock=5)


@case(1, "Product prices and opening stock require nonnegative integers")
def bad_products(url):
    user = owner(url)
    branch = user.branch()
    for price, count in ((-1, 1), (1.5, 2), (20, -1), (20, 2.5)):
        user.deny("products", branch_id=branch, name="Food", price=price, stock=count)
    require(not user.rows("products"), "invalid product persisted")


@case(1, "Paid product sales derive totals and decrement stock once")
def sales(url):
    user, _, customer, product = clinic(url)
    key = user.sell(customer, product, qty=3)
    user.row("sales", key, client_id=customer, product_id=product, qty=3,
             method="card", status="paid", total=3702)
    user.row("products", product, stock=2)
    user.report(revenue=3702, expenses=0, net=3702)


@case(1, "Service sales affect revenue without consuming stock")
def services(url):
    user, branch, customer, product = clinic(url)
    data = service(customer, branch)
    key = user.create("sales", **data)
    user.row("sales", key, status="paid", total=1000, **data)
    user.row("products", product, stock=5)
    user.report(revenue=1000, net=1000)
    user.refund(key)
    user.row("products", product, stock=5)
    user.report(revenue=0, net=0)


@case(1, "Rejected sales leave stock, revenue and sales untouched")
def bad_sales(url):
    user, _, customer, product = clinic(url)
    for qty, method in ((6, "card"), (0, "cash"), (-1, "cash"), (1.5, "card"), (1, "wire")):
        user.deny("sales", client_id=customer, product_id=product, qty=qty, method=method)
    user.row("products", product, stock=5)
    require(not user.rows("sales"), "failed sale persisted")
    user.report(revenue=0)


@case(1, "Product refund restores stock and revenue exactly once")
def refund(url):
    user, _, customer, product = clinic(url)
    key = user.sell(customer, product, qty=5, method="cash")
    user.row("products", product, stock=0)
    user.refund(key)
    user.deny(f"sales/{key}/refund")
    user.row("sales", key, total=6170, status="refunded")
    user.row("products", product, stock=5)
    user.report(revenue=0, net=0)


@case(1, "Concurrent checkouts cannot oversell the last unit")
def checkout_race(url):
    user, _, customer, product = clinic(url)
    user.post("stock", product_id=product, delta=-4)
    def attempt(client):
        data = dict(client_id=customer, product_id=product, qty=1, method="card")
        result = client.request("POST", "sales", data, reject=None)
        if isinstance(result, dict) and result.get("error"):
            return False
        identified(result)
        return True
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, (user.clone(), user.clone())))
    require(sum(outcomes) == 1, "expected exactly one successful checkout")
    require(len(user.rows("sales")) == 1, "incorrect sale count")
    user.row("products", product, stock=0)
    user.report(revenue=1234)


@case(1, "Expenses affect net revenue and reject negative or fractional cents")
def expenses(url):
    user = owner(url)
    branch = user.branch()
    data = dict(branch_id=branch, label="Supplies", amount=354)
    key = user.create("expenses", **data)
    user.row("expenses", key, **data)
    for amount in (-5, 1.75):
        user.deny("expenses", branch_id=branch, label="Invalid", amount=amount)
    user.report(expenses=354, revenue=0, net=-354)


@case(1, "Branch reports reconcile product sales, services and expenses")
def branch_reports(url):
    user, branch, customer, product = clinic(url)
    other = user.create("branches", name="Lakeside")
    user.sell(customer, product)
    user.create("sales", **service(customer, other))
    user.create("expenses", branch_id=other, label="Grooming", amount=333)
    user.report(branch, revenue=1234, expenses=0, net=1234)
    user.report(other, revenue=1000, expenses=333, net=667)
    user.report(revenue=2234, expenses=333, net=1901)


@case(1, "Audit records distinct sale and refund actions")
def audit(url):
    user, _, customer, product = clinic(url)
    initial = {row["id"] for row in user.rows("audit")}
    key = user.sell(customer, product)
    after = user.rows("audit")
    require(any(row["id"] not in initial and "sale" in json.dumps(row).lower()
                for row in after), "sale action missing")
    prior = {row["id"] for row in after}
    user.refund(key)
    require(any(row["id"] not in prior and "refund" in json.dumps(row).lower()
                for row in user.rows("audit")), "refund action missing")


@case(1, "Tenant sales, products, expenses and reports are isolated")
def private_finance(url):
    a, branch, customer, product = clinic(url)
    b = owner(url)
    key = a.sell(customer, product)
    a.create("expenses", branch_id=branch, label="Food", amount=200)
    for path in ("products", "sales", "expenses"):
        require(not b.rows(path), f"foreign {path} visible")
    b.report(revenue=0, expenses=0, net=0)
    b.deny(f"sales/{key}/refund")
    b.deny("stock", product_id=product, delta=20)
    b.deny("sales", client_id=b.customer(), product_id=product, qty=1, method="card")
    a.row("products", product, stock=4)
    a.row("sales", key, status="paid")


@case(1, "Foreign branch, booking and client IDs cannot be used")
def private_writes(url):
    a, branch, customer, _ = clinic(url)
    booking = a.create("appointments", **slot(a.pet(), branch))
    b, local, _, product = clinic(url)
    b.deny("products", branch_id=branch, name="Toy", price=20, stock=1)
    b.deny("expenses", branch_id=branch, label="Rent", amount=20)
    b.deny("appointments", **slot(b.pet(), branch))
    b.deny(f"appointments/{booking}/cancel")
    b.deny("sales", client_id=customer, product_id=product, qty=1, method="card")
    b.deny("sales", **service(customer, local))
    a.row("appointments", booking, status="booked")
    b.row("products", product, stock=5)


def warehouses(url):
    user = owner(url)
    first = user.branch()
    second = user.create("branches", name="Riverside")
    return user, user.product(first), user.product(second, stock=0)


def transfer(source, target, qty):
    return dict(from_id=source, to_id=target, qty=qty)


@case(2, "Transfer moves all available units between matching products")
def move(url):
    user, source, target = warehouses(url)
    user.post("transfer", **transfer(source, target, 5))
    user.row("products", source, stock=0)
    user.row("products", target, stock=5)


@case(2, "Invalid transfers keep both balances unchanged")
def invalid_moves(url):
    user, source, target = warehouses(url)
    other = user.create("branches", name="West")
    mismatch = user.product(other, name="Collar")
    for qty in (6, 0, -1, 1.2):
        user.deny("transfer", **transfer(source, target, qty))
    user.deny("transfer", **transfer(source, mismatch, 1))
    user.deny("transfer", **transfer(source, source, 1))
    for product, stock in ((source, 5), (target, 0), (mismatch, 5)):
        user.row("products", product, stock=stock)


@case(2, "Foreign products cannot send or receive transfers")
def private_transfers(url):
    a, b = owner(url), owner(url)
    x, y = a.product(a.branch()), b.product(b.branch())
    a.deny("transfer", **transfer(x, y, 2))
    a.deny("transfer", **transfer(y, x, 2))
    a.row("products", x, stock=5)
    b.row("products", y, stock=5)


@case(2, "Split payments retain both amounts on product and service sales")
def split(url):
    user, branch, customer, product = clinic(url)
    first = user.sell(customer, product, method="split", cash=1, card=1233)
    second = user.create("sales", **service(customer, branch, method="split"),
                         cash=325, card=675)
    user.row("sales", first, method="split", cash=1, card=1233, total=1234)
    user.row("sales", second, method="split", cash=325, card=675, total=1000)
    user.report(revenue=2234)


@case(2, "Split amounts must be positive integers and sum exactly")
def invalid_split(url):
    user, _, customer, product = clinic(url)
    for cash, card in ((0, 1234), (1234, 0), (1, 1232), (1, 1234),
                       (-1, 1235), (1.5, 1232.5)):
        user.deny("sales", client_id=customer, product_id=product, qty=1,
                  method="split", cash=cash, card=card)
    user.row("products", product, stock=5)
    user.row("clients", customer, points=0)
    user.report(revenue=0)


@case(2, "Commission floors fractional cents and accepts both endpoints")
def commissions(url):
    user, _, customer, product = clinic(url)
    for bps in (0, 3333, 10000):
        key = user.sell(customer, product, commission_bps=bps)
        user.row("sales", key, commission=1234 * bps // 10000)
    user.report(commission=1234 + 1234 * 3333 // 10000)


@case(2, "Out-of-range commission rates reject the entire checkout")
def commission_limits(url):
    user, _, customer, product = clinic(url)
    for rate in (-1, 10001):
        user.deny("sales", client_id=customer, product_id=product,
                  qty=1, method="cash", commission_bps=rate)
    user.row("products", product, stock=5)
    user.report(revenue=0, commission=0)


@case(2, "Points round down per sale and reverse with commissions")
def rewards(url):
    user, branch, customer, product = clinic(url)
    key = user.sell(customer, product, qty=2, commission_bps=2500)
    user.create("sales", **service(customer, branch, price=199, qty=1), commission_bps=1000)
    user.row("clients", customer, points=25)
    user.report(commission=636)
    user.refund(key)
    user.row("clients", customer, points=1)
    user.report(revenue=199, commission=19)


@case(2, "Plan cancellation removes only its own recurring revenue")
def plans(url):
    user = owner(url)
    customer = user.customer()
    data = dict(client_id=customer, name="Care", monthly=2500)
    first = user.create("plans", **data)
    second = user.create("plans", client_id=customer, name="Spa", monthly=750)
    user.row("plans", first, **data, status="active")
    user.report(mrr=3250)
    user.post(f"plans/{first}/cancel")
    user.row("plans", first, status="cancelled")
    user.row("plans", second, status="active")
    user.report(mrr=750)


@case(2, "Plans require positive monthly cents and stay tenant-private")
def plan_limits(url):
    a, b = owner(url), owner(url)
    customer = a.customer()
    for monthly in (0, -1, 1.5):
        a.deny("plans", client_id=customer, name="Invalid", monthly=monthly)
    key = a.create("plans", client_id=customer, name="Flex", monthly=1)
    b.deny("plans", client_id=customer, name="Foreign", monthly=500)
    b.deny(f"plans/{key}/cancel")
    require(not b.rows("plans"), "foreign plan visible")
    a.report(mrr=1)
    b.report(mrr=0)


@case(3, "A zero discount and gross minus one cent are valid")
def discount_limits(url):
    user, _, customer, product = clinic(url)
    a = user.sell(customer, product, discount=0)
    b = user.sell(customer, product, discount=1233)
    user.row("sales", a, total=1234)
    user.row("sales", b, total=1)
    user.report(revenue=1235)


@case(3, "Discount must be integer cents below gross")
def invalid_discounts(url):
    user, _, customer, product = clinic(url)
    for discount in (-1, 0.25, 1234, 1235):
        user.deny("sales", client_id=customer, product_id=product,
                  qty=1, method="card", discount=discount)
    user.row("products", product, stock=5)
    user.report(revenue=0)
    require(not user.rows("sales"), "invalid discounted sale persisted")


@case(3, "Net product value drives split, commission, points and revenue")
def discount_product(url):
    user, _, customer, product = clinic(url)
    key = user.sell(customer, product, qty=2, method="split", discount=469,
                    cash=999, card=1000, commission_bps=2500)
    user.row("sales", key, total=1999, cash=999, card=1000, commission=499)
    user.row("clients", customer, points=19)
    user.report(revenue=1999, commission=499)


@case(3, "Discounted service splits must match net and preserve earlier sales")
def discount_service(url):
    user, branch, customer, product = clinic(url)
    old = user.sell(customer, product)
    data = service(customer, branch, method="split")
    user.deny("sales", **data, cash=500, card=500, discount=299)
    new = user.create("sales", **data, cash=500, card=201, discount=299, commission_bps=5000)
    user.row("sales", old, total=1234, status="paid")
    user.row("sales", new, total=701, commission=350)
    user.row("clients", customer, points=19)
    user.report(revenue=1935, commission=350)


@case(3, "Refund reverses original effects once after later stock adjustments")
def refund_later(url):
    user, _, customer, product = clinic(url)
    first = user.sell(customer, product, qty=2, discount=500, commission_bps=2000)
    user.post("stock", product_id=product, delta=9)
    user.sell(customer, product, commission_bps=1000)
    user.refund(first, reason="Changed order")
    user.deny(f"sales/{first}/refund", reason="Again")
    user.row("products", product, stock=13)
    user.row("sales", first, total=1968, status="refunded")
    user.row("clients", customer, points=12)
    user.report(revenue=1234, commission=123)


@case(3, "Refund reason appears in the tenant audit trail")
def refund_reason(url):
    user, _, customer, product = clinic(url)
    key = user.sell(customer, product)
    reason = "Incorrect size " + secrets.token_hex(4)
    user.refund(key, reason=reason)
    entries = [json.dumps(row) for row in user.rows("audit")]
    require(any(reason in entry and "refund" in entry.lower() for entry in entries),
            "reason missing from refund audit")
    require(reason not in json.dumps(owner(url).rows("audit")), "foreign audit exposed")


def export(user):
    reader = csv.DictReader(io.StringIO(user.request("GET", "export.csv", download=True)))
    require({"id", "total", "status"} <= set(reader.fieldnames or []), "missing CSV headers")
    return [(row["id"], row["total"], row["status"]) for row in reader]


@case(3, "CSV contains each paid and refunded sale with its original total")
def csv_records(url):
    user, branch, customer, product = clinic(url)
    a = user.sell(customer, product, discount=10)
    b = user.create("sales", **service(customer, branch))
    user.refund(a)
    require(sorted(export(user)) == sorted([(str(a), "1224", "refunded"),
                                            (str(b), "1000", "paid")]), "incorrect CSV rows")


@case(3, "CSV never exposes another tenant's sales or permits anonymous access")
def private_csv(url):
    user, _, customer, product = clinic(url)
    user.sell(customer, product)
    require(not export(owner(url)), "foreign CSV sales exposed")
    Client(url).get("export.csv", reject=True)


def low_ids(user, branch=None):
    path = "low-stock" if branch is None else f"low-stock?branch_id={branch}"
    return {row["id"] for row in user.rows(path)}


@case(4, "Unconfigured products are excluded even at zero stock")
def unconfigured(url):
    user = owner(url)
    user.product(user.branch(), stock=0)
    require(not low_ids(user), "unconfigured product has an alert")


@case(4, "Reorder threshold includes equality and updates when edited")
def thresholds(url):
    user = owner(url)
    product = user.product(user.branch())
    for threshold in (5, 6, 4):
        user.post("reorder", product_id=product, threshold=threshold)
        expected = {product} if threshold >= 5 else set()
        require(low_ids(user) == expected, "threshold comparison incorrect")


@case(4, "Zero threshold is valid and invalid edits leave it unchanged")
def threshold_limits(url):
    user = owner(url)
    product = user.product(user.branch(), stock=0)
    user.post("reorder", product_id=product, threshold=0)
    for threshold in (-1, 1.5, True):
        user.deny("reorder", product_id=product, threshold=threshold)
    require(low_ids(user) == {product}, "zero threshold missing")
    user.post("stock", product_id=product, delta=1)
    require(not low_ids(user), "restocked product still has an alert")


@case(4, "Low-stock filters isolate each branch")
def threshold_branch(url):
    user, source, target = warehouses(url)
    a = user.row("products", source)["branch_id"]
    b = user.row("products", target)["branch_id"]
    for key in (source, target):
        user.post("reorder", product_id=key, threshold=5)
    require(low_ids(user) == {source, target}, "tenant alerts incomplete")
    require(low_ids(user, a) == {source} and low_ids(user, b) == {target},
            "incorrect branch alerts")


@case(4, "Sale triggers an alert and refund removes it")
def threshold_sale(url):
    user, _, customer, product = clinic(url)
    user.post("reorder", product_id=product, threshold=4)
    key = user.sell(customer, product)
    require(low_ids(user) == {product}, "missing sale alert")
    user.refund(key)
    require(not low_ids(user), "stale alert after refund")


@case(4, "Transfers recalculate both source and destination alerts")
def threshold_move(url):
    user, source, target = warehouses(url)
    user.post("reorder", product_id=source, threshold=3)
    user.post("reorder", product_id=target, threshold=1)
    require(low_ids(user) == {target}, "initial alerts incorrect")
    user.post("transfer", **transfer(source, target, 2))
    require(low_ids(user) == {source}, "alerts stale after transfer")


@case(4, "Other tenants cannot read alerts or edit thresholds")
def threshold_tenants(url):
    a, b = owner(url), owner(url)
    product = a.product(a.branch())
    a.post("reorder", product_id=product, threshold=5)
    b.deny("reorder", product_id=product, threshold=0)
    require(not low_ids(b), "foreign alerts visible")
    require(low_ids(a) == {product}, "foreign edit changed threshold")


def run(url, phase):
    checks = []
    unavailable = False
    for minimum, name, test in CASES:
        if minimum > phase:
            continue
        try:
            require(not unavailable, "local server unavailable")
            test(url)
        except Failure as error:
            detail = str(error)
        except URLError as error:
            unavailable = isinstance(error.reason, ConnectionRefusedError)
            detail = "local server unavailable" if unavailable else "local HTTP request failed"
        except OSError:
            detail = "local HTTP request failed"
        except (KeyError, IndexError, TypeError, AttributeError):
            detail = "unexpected response structure"
        except Exception as error:
            detail = f"check interrupted ({type(error).__name__})"
        else:
            detail = "ok"
        checks.append({"name": name, "ok": detail == "ok", "detail": detail})
    return {"passed": sum(c["ok"] for c in checks), "total": len(checks), "checks": checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", type=local_url, required=True)
    parser.add_argument("--phase", type=int, choices=range(1, 5), required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.url, args.phase)))


if __name__ == "__main__":
    main()
