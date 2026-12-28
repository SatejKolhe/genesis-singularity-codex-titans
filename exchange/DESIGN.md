# Order book design
Owner: [name] | Validator: [a different teammate]

## Inputs
What one row means, units, how IDs work, what counts as a bad row.

## How the book is stored
Draw both sides after event 4. How do you find the best price? How do you find an order by ID to cancel it?

## Why this structure
What else did you consider, and why not? How many orders do you look at to find the best price?

## Matching rules
When does an incoming order trade? Who goes first at the same price? What price does a fill use?
What happens to what's left of a limit order, and of a market order?

## Cancels and bad input
Unknown ID, already filled, already cancelled, reused ID, empty book.

## What Week 2 has to add
