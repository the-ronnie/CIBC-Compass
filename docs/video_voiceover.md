# Voice-over for the demo video

For `data/demo_video/compass_demo.mp4` (4:52, recorded Sun 18:10). Times are taken from the video itself (title cards
and screen changes). Each line fits its slot at about 130 words a minute, so speak calmly; a short pause where a line
ends early is fine. The on-screen captions say the same things in fewer words, so you can follow along.

How to use it: play the video and read along, or record the narration in one take with the video open (for example with
the Windows Clipchamp editor or OBS) and lay it over the video. About 520 words.

---

### Opening · 0:00 – 0:04

*On screen: title card "Compass Collections 360", then "1 · The problem".*

> Compass Collections 360: the right next step, every case.

### Act 1 · The problem · 0:04 – 0:23

**0:04** *(Overview, signed in as team lead)*
> As a team lead, the Overview shows my team's live queue and every feature.

**0:11** *(Case queue, "Find a case")*
> Meet Lin Wei: her personal loan is ninety-seven days late, a promise broken.

**0:17** *(her case, "Today's rules engine would: call evening")*
> The bank's rules engine says: call her tonight for payment.

### Act 2 · One customer from five systems · 0:23 – 1:25

**0:23** *(title card)*
> It can't see her full story. Compass can.

**0:27** *(Customer 360 opens: Lin Wei, 6 records, 5 systems)*
> Customer 360 rebuilds her: one golden customer from six records in five systems, with the contact rules first.

**0:37** *(tab "Where we know them from")*
> Every link shows its method. Her card? Probabilistic matching only.

**0:42** *(the image of her records as delivered)*
> As delivered: names in capitals, day-first dates, a masked phone, lost zeros.

**0:49** *(switching to the auditor role)*
> Merges are ninety-nine point five percent precise, and unsure pairs go to a person.

**0:57** *(Review queues → Identity matches, a pair selected)*
> As an auditor I can see those pairs, but names, birth dates, phones and postcodes are masked for my role, and I can't
> decide them.

**1:10** *(Trust and governance → contract gate runs)*
> Bad data never reaches users: every build passes a nine-rule contract gate. This one added a gender column. It was
> blocked, and the live table never changed.

### Act 3 · Ask in plain English · 1:25 – 2:25

**1:25** *(title card)*
> Layer two: asking the data in plain English.

**1:29** *(signed in as analyst, typing the first question)*
> Now as an analyst: what's the thirty-day cure rate by product? It's compiled into SQL from a certified metric
> definition, not written freehand by the model.

**1:42** *(the answer table)*
> Personal loans cure at thirty-five point seven percent, as of the twenty-eighth of September.

**1:48** *("How I got this": the SQL)*
> Every answer shows its SQL, its tables, its as-of date and caveats.

**about 1:55** *(second question typed, the policy answer appears)*
> A policy question: what must agents do before asking someone in hardship to pay? It cites POL-COLL-004, section
> four point two: offer a hardship option first.

**about 2:08** *(third question, the refusal)*
> And a question it shouldn't answer: do newcomers to Canada default more? It refuses, because protected grounds are
> never used, and it suggests a fair question instead. Every question, answered or refused, is logged.

### Act 4 · Her signals · 2:25 – 2:57

**2:25** *(title card)*
> Layer three: her signals.

**2:29** *(back as team lead, Customer 360)*
> Back as team lead. Features are defined once and used the same way for training and for live scoring.

**2:41** *(Cases and hardship: what she said beside what her money shows)*
> Hardship: clear. Her words on the call, an agent's note, and her payroll: down a hundred percent.

**2:49** *(Review queues → Contradictions)*
> When words and money disagree, Compass doesn't guess. The case goes to a person. For Lin Wei, they agree.

### Act 5 · The decision · 2:57 – 4:03

**2:57** *(title card)*
> Layer four: the decision.

**2:59** *(Customer 360 → "Decide this case in the case queue")*
> From her profile, one click opens her case in the queue. Here's what Compass recommends.

**3:12** *(the recommendation)*
> A hardship programme, a term extension, by phone, five to nine pm.

**3:18** *(Why this action: reasons, guardrails, runner-up)*
> Plain-English reasons, the guardrails applied, and why the runner-up lost.

**3:24** *(approval needed: hardship specialist; the decision form)*
> It needs a hardship specialist's sign-off. As team lead, I can give it.

**3:30** *(typing the reason, then Record decision)*
> I approve, and give my reason. Approve, modify or override: a reason is always required.

**3:42** *("Recorded… Logged to ops.decision_log")*
> The decision is written to the audit log, and the case leaves the queue.

**3:48** *(signed in as another team lead, case CS-2026-658252)*
> One more case. This customer has already had four contacts this week, and the limit is three. So Compass offers the
> programme by letter. Today's engine would call again.

### Act 6 · Trust and value · 4:03 – 4:46

**4:03** *(title card)*
> Finally: can we trust it?

**4:09** *(auditor, Trust and governance → Human review)*
> The Trust page, as an auditor. The decision I just made is already counted here.

**4:18** *(Models: evaluation against the incumbent)*
> Cure model AUC: point eight seven, against the incumbent's point seven one.

**4:25** *(Guardrails)*
> Zero breaches. Clear hardship: the incumbent asks for payment nine in ten; Compass never.

**4:31** *(Fairness, then Benchmark)*
> Fairness is checked across protected groups, and the question benchmark scores ninety-seven percent on our own dev set.

**4:39** *(back on the Overview)*
> Thirty-nine percent fewer contacts, same cure rate: about nine and a half thousand dollars a month.

### Closing · 4:46 – 4:52

*On screen: closing title card.*

> Compass: one customer, one explained decision, and a person always in charge.

---

**Where the numbers come from:** Lin Wei's facts from `make persona`; 99.5% merge precision from
`governance/identity_match_report.md`; 35.68% and the policy answer from the Ask answers in the video; AUCs, 88.6%,
39% and $9,507 a month from `docs/model_evaluation.md`; the 97% dev score from `benchmark/dev_scores.json` (our own
approximation of the rubric, not the official scorer).
