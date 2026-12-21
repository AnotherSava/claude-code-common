---
name: feedback_one_question_at_a_time
description: Raise one open decision per reply and settle it before the next; never bundle several questions into one message or prompt, bar one per blocked item in a parallel batch reply
metadata:
  type: feedback
---

Raise one open question or decision per reply and settle it before moving to the next. Do not bundle several
questions into one message or one AskUserQuestion call.

**Why:** the user said "i don't like discussing multiple questions in parallel, let's do them one by one"
after being asked four questions at once (in the wow-forever project, on 2026-11-24: add-on direction, bag
UI, tooling, write-up) and answering two of them with "tell me more".

**How to apply:** keep a queue of pending decisions; ask the most blocking one, wait for the answer, then
the next. An explanation the user asks for comes first, then the single next question. A skill that
mandates one combined summary, such as `/wrap-up`'s gate, keeps its own format. So does the single reply
`feedback_batch_replies_when_parallel.md` asks for when several separate requests are in flight: it carries
the one question each blocked item needs, since those belong to different items. Within one item the rule
here holds, so a blocked item with several open decisions shows only its most blocking one.
