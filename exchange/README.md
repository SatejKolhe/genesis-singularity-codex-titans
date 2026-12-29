# Order book
Owner: Satej Kolhe | Validator: Tirth Mungalpara

Language and version: C++17 (g++)

Run from this folder: g++ -std=c++17 -O2 -Wall -Wextra -Iinclude src/order_book.cpp src/main.cpp -o demo && ./demo (Windows: -o demo.exe && ./demo.exe)

Input: orders.txt, one row per event (L, M or X), in arrival order
Output: REST, FILL, EXPIRE, CANCEL, REJECT lines, then OPEN for every order left

Tests: run ../../demo (Windows: ../../demo.exe) inside each folder in tests/, compare with its expected.txt

Limits: one stock, whole-rupee prices, positive whole-share quantities, well-formed rows only
Design: see DESIGN.md | Checks: see VALIDATION.md
