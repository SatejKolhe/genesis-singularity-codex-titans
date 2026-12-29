# Order book design
Owner: Satej Kolhe | Validator: Tirth Mungalpara

## Inputs
Three space-separated row formats: L id B|S price qty (limit), M id B|S 0 qty (market, where 0 is a placeholder price and must never trade at 0), and X id (cancel).

Units: whole number-rupee prices (int64_t integer ticks), whole number-share quantities (int64_t), and unique string IDs (std::string).

Bad rows: unknown opcode outside {L,M,X}, wrong token count, side not in {B, S}, qty <= 0, limit price <= 0.

## How the book is stored
State after Event 4 (L D B 99 6):

Bids (descending price, FIFO per level): 99 -> [D:6]

Asks (ascending price, FIFO per level): 101 -> [B:3] -> [C:5], 102 -> [A:4]

Containers: 
- bids_ as std::map<int64_t, std::list<Order>, std::greater<int64_t>>
- asks_ as std::map<int64_t, std::list<Order>>
- index_ as std::unordered_map<std::string, OrderLoc> with OrderLoc storing {Side, int64_t price, std::list<Order>::iterator}
- seen_ids_ as std::unordered_set<std::string>. 
- Each Order stores a monotonic uint64_t seq so OPEN prints in exact arrival order at EOF.

Best price lookup: bids_.begin()->second.front() (highest bid) and asks_.begin()->second.front() (lowest ask), because empty price levels are erased immediately when their last order leaves.

Cancel lookup: look up id in index_ (O(1) average), 
erase the order directly via its std::list<Order>::iterator (O(1), without shifting or invalidating other iterators at that price level), 
erase the price level from the std::map if the list is now empty (O(log P), or O(1) amortized if you also store the map iterator in OrderLoc), and remove id from index_.

## Why this structure
Alternatives rejected: 
a single flat vector or list forces O(N) linear scans for both best-price discovery and cancels; 
std::priority_queue gives O(1) top access but does not support erasing an arbitrary resting order by ID without lazy-deletion tombstones.

Best-price cost: 
inspects 1 order (the front of the first map node), compared with N orders in a flat list. 
Note that std::unordered_map gives O(1) average cancel lookup (worst-case O(N) under adversarial hash collisions, whereas std::map would bound it to O(log N)).
In a matching engine, order IDs are standard string identifiers (A, B, ord_1042, UUIDs), so std::unordered_map gives true O(1) average cancel lookup without paying O(log N) string comparisons on every cancel.

## Matching rules
Entry condition: limit buy matches asks while best_ask <= limit_price; limit sell matches bids while best_bid >= limit_price; market orders ignore price and match while the opposing side is non-empty.

Tie rule: earliest arrival (front() of the level's std::list) executes first; a partially filled resting order keeps its position at the front of the queue.

Execution price and size: every fill trades at the resting (maker) order's price, with fill quantity equal to min(incoming_qty, resting_qty).

Leftovers: remaining limit quantity rests at the back of its price level (REST <id> <price> <qty>); remaining market quantity expires immediately (EXPIRE <id> <qty>). At EOF, remaining resting orders print as OPEN <id> <B|S> <price> <qty> ordered by arrival seq.

## Cancels and bad input
Unknown ID, already-filled ID, or already-cancelled ID on X emits REJECT <id> with no state change.

Malformed rows abort with "Bad row", whereas a reused ID is a valid row that emits REJECT <id> and continues.

Market order on an empty opposing book emits EXPIRE <id> <qty>.

## What Week 2 has to add
Separate networking layer (newline-delimited JSON over TCP using new_order/cancel and ack/fill/book_update) feeding the unchanged matching core, multi-symbol routing, fractional tick scaling (e.g., paise as integer ticks), trader/client IDs separate from order IDs, account affordability and risk checks, and full input validation before mutating book state.