# Demo video script (target 2:40, limit 3:00)

Record the live site. Have the AWS console open on the Step Functions state machine `seatsmith-plan` for the last beat.

**0:00 Who it is for (15 s)**
"Planning a winter wedding: 300 guests, grandparents who should be away from the draught, two uncles who must never share a table, and a family that RSVPs the night before. Doing this by hand takes days. SeatSmith does it in a second."

**0:15 Generate (35 s)**
Click Try a demo wedding. Show Guests 300, Rules about 190. Press Generate seating plan.
"300 of 300 seated, 51 of 52 preferences met, solver time about 400 ms." Open the one unmet preference to show it explains itself.

Show the stat "elders at a warm table" (e.g. 10/11) and the warm badge on T1 to T3: "Grandparents go to the warm tables by the heater, family ties and hard rules still hold."

**0:50 Conflict message (20 s)**
Tables tab: set 2 tables. Generate: "301 guests but only 40 seats". Restore the tables.
"If no plan exists it says why, in plain words, never a bad plan."

**1:10 Live re-solve (50 s)**  <- the core moment
Add a guest "Late RSVP Sharma", family Sharma, Add and re-plan.
"One new guest. Nobody else moved." Show the "0 moved" banner and the highlighted seat.
Then New rule: pick two guests who currently share a table, type "Must not sit together". Re-plan: the banner lists exactly who moved ("2 guests moved") and from where.

**2:00 Where AWS fits (40 s)**
Show the architecture in README, then the Step Functions execution graph.
"Amplify serves the app. API Gateway and Lambda take the request. A Step Functions Express workflow runs Load, Solve or Resolve, Save, with DynamoDB for storage. The solver is plain Python in Lambda. Everything is Terraform."

**2:40 Close (10 s)**
"400 guests seated in under two seconds on AWS, load tested, and live at the link in the description."

Before recording: open the site once so the functions are warm; use a fresh demo event.
