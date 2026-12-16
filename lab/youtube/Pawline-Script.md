# Baliza Lab · Pawline

English narration · A without Baliza · B with Baliza 1.0.6

## 00:00 · Three bugs. Who caught them?

Both apps passed the same 50 checks. Then we put 3 bugs into copies of each one. The tests on the left caught just 1. The ones on the right caught all 3. So, what changed?

## 00:12 · One brief, two agents

We asked two independent agents to build Pawline, a veterinary clinic app. Same model, same brief. Only the agent on the right had Baliza, a tool that reviews code as the agent works.

## 00:24 · The starting line

We sent the requests less than a millisecond apart. Each agent decided how to organize the code, what to document, and which tests to write.

## 00:33 · Watch the files grow

Watch the file trees. On the left, the server handles the business rules. On the right, the agent splits out a database module and a service layer.

## 00:43 · A working clinic

Here's what the clinic staff saw. Both apps could book appointments, sell products and track stock. But what happens when you sell the very last item?

## 00:52 · The nine seconds that mattered

Just over 17 minutes in, Baliza flagged two missing cases. Adjusting stock to zero, and selling the last unit. Nine seconds later, the agent saved a test covering both.

## 01:04 · Same code, different tests

To check what that edit did, we held the app code fixed. We ran the tests from just before the alert, then the tests from just after it.

## 01:13 · The result on identical code

We broke each rule separately. The old tests let both stock bugs through. The new test caught both. That gives us a concrete example of how one reminder helped.

## 01:23 · More branches, more rules

Next, the clinic opened more branches. Now a sale could combine cash and card, earn loyalty points and pay a commission. A single change reached several parts of each app.

## 01:34 · Would a refund still work?

Then we added discounts. Refunds had to reverse exactly what the customer paid. Through all 3 releases, both apps passed every product and browser check.

## 01:45 · A new agent takes over

For the last change, we started fresh conversations. The new agents inherited the files, without the original chat. Their job was to add low stock alerts.

## 01:55 · What the next agent sees

Look at the first line on the right. It points straight to the database, the business rules, and the tests. Three files had notes like this.

## 02:04 · Before the first save

On the left, the agent listed the files and rewrote the app without reading the source first. On the right, the agent asked to read files 78 times, including repeats. Its first test run passed.

## 02:17 · The returning customer

Both apps passed on fresh installations. But when we brought back a customer account from the first release, the access check failed on the left. After a fix, both passed the upgrade and refund checks.

## 02:29 · How much changed?

Count the lines added and removed. The rewrite touched 2,533 lines on the left, compared with 111 on the right. Delivery took 47 minutes versus just over 8, including the review and repair.

## 02:44 · Where complexity landed

The project on the right actually had more code. Yet its longest Python function was 125 lines. On the left, a single function reached 317.

## 02:55 · Test count versus detection

The left agent finished with more tests. We tried those same 3 defects again. The result held. One caught on the left, all 3 on the right.

## 03:05 · What the API counted

Across all four phases, the right side used 45% fewer text tokens. That includes planning, code, tests and repairs. We counted each input and output token once.

## 03:18 · Isolating the image charge

Both agents could generate images. Only the one on the right did. We can't tell whether Baliza influenced that choice. So we separated the image charge from development.

## 03:28 · Development cost by phase

At first, the difference was less than a cent. Watch the gap widen at handoff. The estimated development cost came to $1.40 on the left and 79 cents on the right. That's 43.8% less in this run.

## 03:43 · What this run shows

One run can't tell us how much of that gap came from Baliza. But we can point to the moment a reminder became a test, and that test caught two real regressions in our experiment.
