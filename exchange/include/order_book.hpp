#pragma once

#include <cstdint>
#include <functional>
#include <list>
#include <map>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

enum class Side { Buy, Sell };

enum class EventType { Rest, Fill, Cancel, Expire, Reject };

struct Order {
    std::string id;
    Side side;
    int64_t price;
    int64_t qty;
    uint64_t seq;
};

struct Event {
    EventType type;
    std::string incoming_id;
    std::string resting_id;
    int64_t price = 0;
    int64_t qty = 0;
};

class OrderBook {
public:
    std::vector<Event> submit_limit(const std::string& id, Side side, int64_t price, int64_t qty);
    std::vector<Event> submit_market(const std::string& id, Side side, int64_t qty);
    std::vector<Event> cancel(const std::string& id);
    std::vector<Order> open_orders() const;
    void assert_invariants() const;

private:
    struct OrderLoc {
        Side side;
        int64_t price;
        std::list<Order>::iterator it;
    };

    std::vector<Event> process_order(const std::string& id, Side side, bool is_limit, int64_t limit_price, int64_t qty);

    std::map<int64_t, std::list<Order>, std::greater<int64_t>> bids_;
    std::map<int64_t, std::list<Order>> asks_;
    std::unordered_map<std::string, OrderLoc> index_;
    std::unordered_set<std::string> seen_ids_;
    uint64_t next_seq_ = 0;
};