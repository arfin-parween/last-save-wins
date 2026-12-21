---
type: llm
focus: trace
weight: 1
---

The server refuses a save with an outdated version and one with no version, and the comparison and the write cannot be interrupted by another save (for example a conditional write in the store, not a check followed by an await and then a write).
