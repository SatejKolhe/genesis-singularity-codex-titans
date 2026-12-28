# Order book
Owner: [name] | Validator: [a different teammate]
Language and version: [e.g. Python 3.11]
Run from this folder: [exact command]
Input: orders.txt, one row per event (L, M or X), in arrival order
Output: REST, FILL, EXPIRE, CANCEL, REJECT lines, then OPEN for every order left
Tests: run the same command inside each folder in tests/, compare with its expected.txt
Limits: one stock, whole-rupee prices, positive whole-share quantities, well-formed rows only
Design: see DESIGN.md | Checks: see VALIDATION.md
