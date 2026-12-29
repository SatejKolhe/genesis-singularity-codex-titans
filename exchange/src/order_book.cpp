#include "order_book.hpp"

#include <algorithm>
#include <cassert>

std::vector<Event> OrderBook::submit_limit(const std::string& id, Side side, int64_t price, int64_t qty) {
    return process_order(id, side, true, price, qty);
}

std::vector<Event> OrderBook::submit_market(const std::string& id, Side side, int64_t qty) {
    return process_order(id, side, false, 0, qty);
}

std::vector<Event> OrderBook::process_order(const std::string& id, Side side, bool is_limit, int64_t limit_price, int64_t qty) {
    std::vector<Event> events;

    if (seen_ids_.count(id)) {
        events.push_back({EventType::Reject, id, "", 0, 0});
        return events;
    }
    seen_ids_.insert(id);

    if (side == Side::Buy) {
        while (qty > 0 && !asks_.empty()) {
            auto level_it = asks_.begin();
            if (is_limit && level_it->first > limit_price) {
                break;
            }
            auto& queue = level_it->second;
            Order& resting = queue.front();

            int64_t trade_qty = std::min(qty, resting.qty);
            events.push_back({EventType::Fill, id, resting.id, resting.price, trade_qty});
            qty -= trade_qty;
            resting.qty -= trade_qty;

            if (resting.qty == 0) {
                index_.erase(resting.id);
                queue.pop_front();
                if (queue.empty()) {
                    asks_.erase(level_it);
                }
            }
        }
    } else {
        while (qty > 0 && !bids_.empty()) {
            auto level_it = bids_.begin();
            if (is_limit && level_it->first < limit_price) {
                break;
            }
            auto& queue = level_it->second;
            Order& resting = queue.front();

            int64_t trade_qty = std::min(qty, resting.qty);
            events.push_back({EventType::Fill, id, resting.id, resting.price, trade_qty});
            qty -= trade_qty;
            resting.qty -= trade_qty;

            if (resting.qty == 0) {
                index_.erase(resting.id);
                queue.pop_front();
                if (queue.empty()) {
                    bids_.erase(level_it);
                }
            }
        }
    }

    if (qty > 0) {
        if (is_limit) {
            uint64_t seq = ++next_seq_;
            if (side == Side::Buy) {
                auto& queue = bids_[limit_price];
                queue.push_back({id, side, limit_price, qty, seq});
                index_[id] = {side, limit_price, std::prev(queue.end())};
            } else {
                auto& queue = asks_[limit_price];
                queue.push_back({id, side, limit_price, qty, seq});
                index_[id] = {side, limit_price, std::prev(queue.end())};
            }
            events.push_back({EventType::Rest, id, "", limit_price, qty});
        } else {
            events.push_back({EventType::Expire, id, "", 0, qty});
        }
    }

    return events;
}

std::vector<Event> OrderBook::cancel(const std::string& id) {
    std::vector<Event> events;

    auto idx_it = index_.find(id);
    if (idx_it == index_.end()) {
        events.push_back({EventType::Reject, id, "", 0, 0});
        return events;
    }

    OrderLoc loc = idx_it->second;
    int64_t cancelled_qty = loc.it->qty;

    if (loc.side == Side::Buy) {
        auto level_it = bids_.find(loc.price);
        level_it->second.erase(loc.it);
        if (level_it->second.empty()) {
            bids_.erase(level_it);
        }
    } else {
        auto level_it = asks_.find(loc.price);
        level_it->second.erase(loc.it);
        if (level_it->second.empty()) {
            asks_.erase(level_it);
        }
    }

    index_.erase(idx_it);
    events.push_back({EventType::Cancel, id, "", 0, cancelled_qty});
    return events;
}

std::vector<Order> OrderBook::open_orders() const {
    std::vector<Order> result;
    result.reserve(index_.size());

    for (const auto& [price, queue] : bids_) {
        result.insert(result.end(), queue.begin(), queue.end());
    }
    for (const auto& [price, queue] : asks_) {
        result.insert(result.end(), queue.begin(), queue.end());
    }

    std::sort(result.begin(), result.end(),
              [](const Order& a, const Order& b) { return a.seq < b.seq; });
    return result;
}

void OrderBook::assert_invariants() const {
    size_t count = 0;

    for (const auto& [price, queue] : bids_) {
        assert(!queue.empty());
        for (const Order& o : queue) {
            assert(o.qty > 0);
            assert(o.price == price);
            assert(o.side == Side::Buy);
            ++count;
        }
    }
    for (const auto& [price, queue] : asks_) {
        assert(!queue.empty());
        for (const Order& o : queue) {
            assert(o.qty > 0);
            assert(o.price == price);
            assert(o.side == Side::Sell);
            ++count;
        }
    }

    assert(count == index_.size());
    if (!bids_.empty() && !asks_.empty()) {
        assert(bids_.begin()->first < asks_.begin()->first);
    }
}