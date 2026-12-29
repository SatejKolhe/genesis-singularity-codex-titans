#include "order_book.hpp"

#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace {

bool parse_int64(const std::string& token, int64_t& out) {
    try {
        size_t pos = 0;
        out = std::stoll(token, &pos);
        return pos == token.size();
    } catch (...) {
        return false;
    }
}

void print_events(const std::vector<Event>& events) {
    for (const Event& e : events) {
        switch (e.type) {
            case EventType::Rest:
                std::cout << "REST " << e.incoming_id << ' ' << e.price << ' ' << e.qty << '\n';
                break;
            case EventType::Fill:
                std::cout << "FILL " << e.incoming_id << ' ' << e.resting_id << ' '
                          << e.price << ' ' << e.qty << '\n';
                break;
            case EventType::Cancel:
                std::cout << "CANCEL " << e.incoming_id << ' ' << e.qty << '\n';
                break;
            case EventType::Expire:
                std::cout << "EXPIRE " << e.incoming_id << ' ' << e.qty << '\n';
                break;
            case EventType::Reject:
                std::cout << "REJECT " << e.incoming_id << '\n';
                break;
        }
    }
}

}  // namespace

int main() {
    std::ifstream in("orders.txt");
    if (!in.is_open()) {
        std::cerr << "Missing orders.txt\n";
        return 1;
    }

    OrderBook book;
    std::string line;

    while (std::getline(in, line)) {
        std::istringstream iss(line);
        std::vector<std::string> tokens;
        std::string tok;
        while (iss >> tok) {
            tokens.push_back(tok);
        }
        if (tokens.empty()) {
            continue;
        }

        const std::string& op = tokens[0];
        if (op == "L" || op == "M") {
            if (tokens.size() != 5) {
                std::cerr << "Bad row\n";
                return 1;
            }
            const std::string& id = tokens[1];
            const std::string& side_tok = tokens[2];
            int64_t price = 0;
            int64_t qty = 0;

            if ((side_tok != "B" && side_tok != "S") ||
                !parse_int64(tokens[3], price) ||
                !parse_int64(tokens[4], qty) ||
                qty <= 0) {
                std::cerr << "Bad row\n";
                return 1;
            }

            Side side = (side_tok == "B") ? Side::Buy : Side::Sell;
            std::vector<Event> events;

            if (op == "L") {
                if (price <= 0) {
                    std::cerr << "Bad row\n";
                    return 1;
                }
                events = book.submit_limit(id, side, price, qty);
            } else {
                if (price != 0) {
                    std::cerr << "Bad row\n";
                    return 1;
                }
                events = book.submit_market(id, side, qty);
            }

            book.assert_invariants();
            print_events(events);
        } else if (op == "X") {
            if (tokens.size() != 2) {
                std::cerr << "Bad row\n";
                return 1;
            }
            auto events = book.cancel(tokens[1]);
            book.assert_invariants();
            print_events(events);
        } else {
            std::cerr << "Bad row\n";
            return 1;
        }
    }

    for (const Order& o : book.open_orders()) {
        char side_char = (o.side == Side::Buy) ? 'B' : 'S';
        std::cout << "OPEN " << o.id << ' ' << side_char << ' ' << o.price << ' ' << o.qty << '\n';
    }

    return 0;
}