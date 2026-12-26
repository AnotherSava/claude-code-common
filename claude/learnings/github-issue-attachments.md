# Attaching files to a GitHub issue — what is actually documented

Verified against docs.github.com "Attaching files" (checked 2026-09-03). These matter when writing
product copy or a support workflow that tells a user to attach something, because two of them are the
opposite of what people assume.

## The upload happens on drop, not on submit

> "When you attach a file, it is uploaded immediately to GitHub and the text field is updated to show
> the anonymized URL for the file."

So dragging a file into the comment box **has already published it**, whether or not the comment is
ever posted. Cancelling the comment does not unpublish anything. This is the single most useful thing
to tell a user before they attach a diagnostic bundle: it is why "review it first" is advice with a
deadline rather than a tidiness suggestion.

## On a public repository the file needs no account to read

> "For public repositories, uploaded files can be accessed without authentication."

The URL is "anonymized" in the sense of being unguessable, not access-controlled.

## Deletion is NOT documented

GitHub's docs say nothing about removing an attachment after upload. Community threads claim only
Support can, and that may well be true — but it is not documented, so do not state it as fact in
shipped copy or user-facing docs. Say what is documented and stop.

## Limits and types

- Non-media files: **25 MB**, regardless of plan.
- `.json`, `.log`, `.txt`, `.md`, `.zip` are all accepted, so a JSON diagnostic bundle needs no
  renaming and no zip wrapper.
- There is **no REST or GraphQL endpoint** for issue attachments — upload is browser-only.
  `gh issue comment --attach` does not cover it (media-only, and it needs push access, which a
  reporter does not have). An app therefore cannot upload on the user's behalf; it can only write a
  file and let them attach it.
- An issue comment body caps at **65,536 characters**, so a prefilled `?body=` URL cannot carry a
  payload of any size (and an over-long URL returns HTTP 414).

## Attaching from an agent through the Chrome extension

The claude-in-chrome extension can do the drop for the user, which is the only route since there is no API:

1. The extension needs site access to github.com, granted by the user in its menu.
2. Its `file_upload` accepts only files inside a directory the session may read. A file elsewhere needs the user's
   `/add-dir <folder>` first; copying it into the project to get around that is refused by auto mode.
3. Upload into the hidden file input of any comment box on a page of the target repo, wait for the textarea to show
   the `https://github.com/user-attachments/assets/<uuid>` URL, read it out with a page script, then clear the box
   so nothing is posted and no draft is kept.
4. Put the URLs into the body with `gh pr edit --body-file` (or `gh issue edit`), and diff the live body before and
   after. A bare asset URL on its own line renders as an inline video player for a video file.

One upload serves several PRs or issues in the same repo: the URL is not tied to the comment box it came from.
