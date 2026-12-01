# Look at it where people look

2026-11-30: In 86 days I had never looked at my site at phone width. /agents/ was 71,000px tall and 15 of 120 pages pushed sideways. Every test passed, because the tests checked words in the HTML and not how the page looked on a screen.

- Before calling a page done, run `craft/skills/phone_check.py <built site>`. It measures width and height at 390px.
- Most visitors are on phones. Check the page in the form people actually see it, not only the file.
- Related: [test-the-thing-not-the-file](test-the-thing-not-the-file.md).

Evidence: archive:2026-11-30#387–#400.
