---
title: tip calculator
checks:
  - python3 -c "from tip import tip; assert tip(100, 15) == 15; assert tip(80, 18) == 14"
---

# Goal

Write tip.py with one function, tip(bill, percent), that returns the tip as an int
rounded half up. tip(100, 15) is 15. tip(80, 18) is 14.

## Acceptance criteria

- tip.py imports with no arguments other than bill and percent.
- Both asserts in the check command pass.
