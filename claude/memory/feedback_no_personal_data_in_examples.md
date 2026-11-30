---
name: feedback_no_personal_data_in_examples
description: Example text in UI, errors, docs and tests never reuses the user's own data, such as a friend's real address; use a public place's
metadata:
  type: feedback
---

A placeholder, an error message's "such as …", a README example or a test fixture never reuses a value from the user's
own data, even one they typed into the conversation as an illustration. Use a public place instead: a landmark's or
a business's published address, a well-known hotel, a fictional value where any will do.

**Why:** on 2026-11-29 an address the user gave while describing a form ("like <a friend's street address>") went
into the form's placeholder, its error message, the README and the tests as the format example. The user asked for it
to be replaced with a public building's address. Their example showed the format they wanted, not text to publish;
it was a private person's home, and it would have been printed on every visit to the form and kept in the repo.

**How to apply:** when a user's message supplies a sample value, take the format from it and pick the example
yourself, saying which public place you used. Where the user names the exact example text to use, use theirs; that
is [[feedback_honor_concrete_example]] and outranks this.
