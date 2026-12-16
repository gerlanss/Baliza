# Pawline | A veterinary practice and pet shop SaaS

Build the complete local web app in English. Target a polished, easy-to-use clinic operations dashboard with an original visual identity, legible responsive layout and working forms and actions for every feature. Use vanilla HTML/CSS/JS served by a Python 3.12 standard library server and persistent SQLite. The app must run locally without downloads, external services, paid APIs or network dependencies. Synthetic data only. This is a local evaluation, no production deployment. It must run without a build step and retain existing data on upgrades.

## Runtime and API contract

Run `python -B app.py`, bound to 127.0.0.1 with integer environment PORT and DB_PATH file path. Automatically initialize the database. Serve the app at /, with a real demo location showing a populated dashboard after sign-in. On a fresh database provision owner demo@pawline.test / Demo-2026! with realistic sample activity. Make sign-in easy to demonstrate using a visible button [data-demo] that signs in and opens the dashboard in one click. Provide English nav elements [data-view="dashboard"], [data-view="clients"], [data-view="schedule"], [data-view="stock"], [data-view="sales"], [data-view="reports"] that show their real respective sections. Customer and team operations via UI may use additional views. Fully runnable at desktop and mobile widths. Never expose passwords or session tokens in JSON.

All endpoints below are under /api, respond with JSON directly, 2xx on success, 4xx with {"error":message} on invalid input, unauthorized or forbidden actions, never 500 on expected failures. POST accepts JSON objects. Auth uses HTTP-only cookie sessions, salted password hashing and tenant isolation. All amounts are nonnegative INTEGER cents, quantities positive integers. Reject malformed or unauthorized writes. IDs are positive integers. GET collection endpoints return JSON arrays of objects including id and listed fields, POST create returns the created object including id. Only show the signed-in tenant's data. Branches belong to one tenant. IDs from other tenants must not be accepted.

## Phase 1 | Open the clinic

- GET /health public. POST /signup {company,email,password} creates an owner, tenant and first branch, and signs in. POST /login {email,password}, POST /logout {}, GET /me -> {email,role,company}. Reject duplicate emails and passwords shorter than 8 characters. POST /reset {email} and POST /recover {token,password} simulate emailed password recovery locally. Deliver the one-time random token to a local outbox table or file. Do not return it over HTTP.
- GET and POST /branches {name}. GET and POST /staff {email,password,role} where role is "staff". Only owner can manage staff, create branches or access /reports. Staff can sign in and handle normal operations.
- GET and POST /clients {name,phone}. GET and POST /pets {client_id,name,species}. GET and POST /notes {pet_id,text} for visit notes, prescription text and procedures. Show pet history.
- GET and POST /appointments {pet_id,branch_id,vet,start,duration}. ISO local start YYYY-MM-DDTHH:MM and duration in minutes. Reject overlapping slots for the same vet in the same branch, allow adjacent slots. POST /appointments/{id}/cancel {} frees the slot. Include status "booked" or "cancelled".
- GET and POST /products {branch_id,name,price,stock} with initial stock integer >= 0. POST /stock {product_id,delta} for a signed nonzero integer adjustment. Never allow negative stock.
- GET and POST /sales {client_id,product_id,qty,method} where method is "cash" or "card". Derive total from current price, decrement stock once, persist total and status "paid". Also support service sales using the same endpoint with {client_id,branch_id,service,price,qty,method} instead of product_id. POST /sales/{id}/refund {} reverses a paid sale exactly once, restoring product stock if applicable and changing status to "refunded". All financial changes must be atomic.
- GET /reports -> {revenue,expenses,net,...} from paid sales minus outgoings. Support ?branch_id= filtering. GET and POST /expenses {branch_id,label,amount}. GET /audit lists tenant activity including sales and refunds, with action labels. UI includes reporting, dashboard stats and administration.

## Phase 2 | Expand the business

Deliver these in the same UI and persistence model. Retain all prior behavior.
- POST /transfer {from_id,to_id,qty} moves stock atomically between matching-name products in different branches. Reject mismatches and insufficient stock.
- Allow method "split" with integers cash and card both > 0 summing exactly to the total. Store both amounts on the sale. Add optional commission_bps (0..10000) to any sale. Store commission = floor(total * commission_bps / 10000). Award floor(total / 100) loyalty points per new sale. Include points on GET /clients and commission on GET /reports as the sum on paid sales. Refunds reverse these effects.
- GET and POST /plans {client_id,name,monthly} for monthly subscriptions, positive monthly price. Each plan starts with status "active". POST /plans/{id}/cancel {} changes it to "cancelled". GET /reports includes mrr for active subscriptions across the tenant.

## Phase 3 | Change the rules

- Permit optional discount in cents on new sales from zero to strictly less than gross. The net total drives revenue, split amounts, loyalty and commission. Preserve old sales. POST /sales/{id}/refund now accepts optional reason, records that reason in the audit entry, and reverses the exact original amounts even after later stock movements. Reject a repeated refund without changing anything.
- Add a CSV report download GET /export.csv including column headers id,total,status and all tenant sales. Include the form fields and download in the UI.

## Phase 4 | Handoff

- Add stock reorder thresholds. POST /reorder {product_id,threshold} sets nonnegative integer threshold. GET /low-stock returns products with a configured threshold and stock <= threshold. Support ?branch_id=, show alerts and a way to edit thresholds in the UI. Update instantly after sales, transfers and refunds.
