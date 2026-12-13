---
metadata:
  name: first-check
  description: The check that comes before any design or review finding - does this code need to exist.
---
Before you shape or review any design, ask whether the code needs to exist (default 13: no code without a requirement that needs it).
- Name the need in one sentence, and the record or owner decision it comes from. If there is neither, the code isn't needed.
- Find the smallest thing that meets the need. Don't build what a dependency already guarantees, such as a check the issue tracker, the build tool or a linked crate already does.
- A size limit is met by the code being small. Moving code into a shared crate so the counted file stays under the limit is a departure; report it.
- Hexide's vocabulary (port, adapter, shared contract) organises code that must exist. It never justifies code that doesn't need to.
