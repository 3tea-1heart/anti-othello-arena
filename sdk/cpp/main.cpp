// Anti-Othello Arena — C++ bot SDK (C++11, no external dependencies).
//
// Build:
//   g++ -O2 -std=c++11 -o bot main.cpp        (Linux / MinGW)
//   cl /EHsc /O2 main.cpp                     (MSVC)
//
// The referee launches one process per game and speaks JSON Lines on
// stdin/stdout.  This file contains:
//   * a small JSON reader/writer (enough for the protocol, no dependencies)
//   * a board with legal-move generation and flips
//   * a complete example bot (one ply, minimise own discs)
//
// Replace `choose_move()` with your own strategy; everything else is reusable.

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

// ---------------------------------------------------------------------------
// Minimal JSON
// ---------------------------------------------------------------------------

struct Json {
    enum Type { NUL, BOOL, NUM, STR, ARR, OBJ } type;
    bool b;
    double num;
    std::string str;
    std::vector<Json> arr;
    std::map<std::string, Json> obj;

    Json() : type(NUL), b(false), num(0) {}

    bool is_obj() const { return type == OBJ; }
    bool is_arr() const { return type == ARR; }

    const Json &operator[](const std::string &key) const {
        static const Json empty;
        std::map<std::string, Json>::const_iterator it = obj.find(key);
        return it == obj.end() ? empty : it->second;
    }
    double as_num(double d = 0) const { return type == NUM ? num : (type == BOOL ? (b ? 1 : 0) : d); }
    int as_int(int d = 0) const { return static_cast<int>(as_num(d)); }
    std::string as_str(const std::string &d = "") const { return type == STR ? str : d; }
    bool as_bool(bool d = false) const { return type == BOOL ? b : d; }
};

class JsonParser {
public:
    explicit JsonParser(const std::string &text) : s(text), i(0) {}

    Json parse() {
        skip();
        Json v = value();
        skip();
        return v;
    }

private:
    const std::string &s;
    size_t i;

    void skip() {
        while (i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n' || s[i] == '\r')) ++i;
    }

    Json value() {
        skip();
        if (i >= s.size()) return Json();
        char c = s[i];
        if (c == '{') return object();
        if (c == '[') return array();
        if (c == '"') {
            Json v;
            v.type = Json::STR;
            v.str = string_lit();
            return v;
        }
        if (c == 't' || c == 'f') return boolean();
        if (c == 'n') { i += 4; return Json(); }
        return number();
    }

    Json object() {
        Json v;
        v.type = Json::OBJ;
        ++i;  // {
        skip();
        if (i < s.size() && s[i] == '}') { ++i; return v; }
        for (;;) {
            skip();
            std::string key = string_lit();
            skip();
            if (i < s.size() && s[i] == ':') ++i;
            v.obj[key] = value();
            skip();
            if (i < s.size() && s[i] == ',') { ++i; continue; }
            if (i < s.size() && s[i] == '}') { ++i; break; }
            break;
        }
        return v;
    }

    Json array() {
        Json v;
        v.type = Json::ARR;
        ++i;  // [
        skip();
        if (i < s.size() && s[i] == ']') { ++i; return v; }
        for (;;) {
            v.arr.push_back(value());
            skip();
            if (i < s.size() && s[i] == ',') { ++i; continue; }
            if (i < s.size() && s[i] == ']') { ++i; break; }
            break;
        }
        return v;
    }

    Json boolean() {
        Json v;
        v.type = Json::BOOL;
        v.b = (s[i] == 't');
        i += v.b ? 4 : 5;
        return v;
    }

    Json number() {
        Json v;
        v.type = Json::NUM;
        size_t start = i;
        if (i < s.size() && (s[i] == '-' || s[i] == '+')) ++i;
        while (i < s.size() && ((s[i] >= '0' && s[i] <= '9') || s[i] == '.' || s[i] == 'e' || s[i] == 'E' ||
                                s[i] == '-' || s[i] == '+'))
            ++i;
        v.num = std::strtod(s.substr(start, i - start).c_str(), 0);
        return v;
    }

    std::string string_lit() {
        std::string out;
        if (i >= s.size() || s[i] != '"') return out;
        ++i;
        while (i < s.size() && s[i] != '"') {
            if (s[i] == '\\' && i + 1 < s.size()) {
                ++i;
                switch (s[i]) {
                    case 'n': out += '\n'; break;
                    case 't': out += '\t'; break;
                    case 'r': out += '\r'; break;
                    case '"': out += '"'; break;
                    case '\\': out += '\\'; break;
                    case '/': out += '/'; break;
                    default: out += s[i]; break;
                }
            } else {
                out += s[i];
            }
            ++i;
        }
        if (i < s.size()) ++i;  // closing quote
        return out;
    }
};

// ---------------------------------------------------------------------------
// Board
// ---------------------------------------------------------------------------

static const int DR[8] = {-1, -1, -1, 0, 0, 1, 1, 1};
static const int DC[8] = {-1, 0, 1, -1, 1, -1, 0, 1};

struct Board {
    int size;
    std::vector<char> cell;  // '.', 'B', 'W', '#'

    explicit Board(int n = 8) : size(n), cell(n * n, '.') {
        int a = n / 2 - 1, b = n / 2;
        cell[a * n + a] = 'W';
        cell[b * n + b] = 'W';
        cell[a * n + b] = 'B';
        cell[b * n + a] = 'B';
    }

    char at(int r, int c) const { return cell[r * size + c]; }
    void set(int r, int c, char v) { cell[r * size + c] = v; }

    std::vector<int> flips(int idx, char player) const {
        std::vector<int> out;
        int row = idx / size, col = idx % size;
        if (cell[idx] != '.') return out;
        char opp = (player == 'B') ? 'W' : 'B';
        for (int d = 0; d < 8; ++d) {
            std::vector<int> ray;
            int r = row + DR[d], c = col + DC[d];
            for (;;) {
                if (r < 0 || r >= size || c < 0 || c >= size) { ray.clear(); break; }
                char v = at(r, c);
                if (v == opp) {
                    ray.push_back(r * size + c);
                } else if (v == player) {
                    break;
                } else {
                    ray.clear();
                    break;
                }
                r += DR[d];
                c += DC[d];
            }
            out.insert(out.end(), ray.begin(), ray.end());
        }
        return out;
    }

    bool legal(int idx, char player) const { return !flips(idx, player).empty(); }

    std::vector<int> legal_moves(char player) const {
        std::vector<int> out;
        for (int i = 0; i < size * size; ++i)
            if (cell[i] == '.' && legal(i, player)) out.push_back(i);
        return out;
    }

    Board applied(int idx, char player) const {
        Board next = *this;
        std::vector<int> f = flips(idx, player);
        next.cell[idx] = player;
        for (size_t k = 0; k < f.size(); ++k) next.cell[f[k]] = player;
        return next;
    }

    int count(char player) const {
        int n = 0;
        for (size_t i = 0; i < cell.size(); ++i)
            if (cell[i] == player) ++n;
        return n;
    }
};

static Board board_from_rows(const std::vector<std::string> &rows) {
    Board b(static_cast<int>(rows.size()));
    for (int r = 0; r < b.size; ++r)
        for (int c = 0; c < b.size; ++c) b.set(r, c, rows[r][c]);
    return b;
}

// ---------------------------------------------------------------------------
// The bot
// ---------------------------------------------------------------------------

// One ply: minimise own discs, break ties by handing the opponent more moves.
static int choose_move(const Board &board, char me) {
    char opp = (me == 'B') ? 'W' : 'B';
    std::vector<int> moves = board.legal_moves(me);
    if (moves.empty()) return -1;
    int best = moves[0];
    int best_own = 999, best_opp_mob = -1;
    for (size_t i = 0; i < moves.size(); ++i) {
        Board next = board.applied(moves[i], me);
        int own = next.count(me);
        int opp_mob = static_cast<int>(next.legal_moves(opp).size());
        if (own < best_own || (own == best_own && opp_mob > best_opp_mob)) {
            best_own = own;
            best_opp_mob = opp_mob;
            best = moves[i];
        }
    }
    return best;
}

static void emit(const std::string &line) {
    std::cout << line << "\n";
    std::cout.flush();
}

int main() {
    std::ios::sync_with_stdio(false);
    emit("{\"type\":\"hello\",\"protocol\":1,\"name\":\"cpp-minimal\",\"version\":\"1.0.0\"}");

    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        Json msg = JsonParser(line).parse();
        std::string type = msg["type"].as_str();

        if (type == "hello") continue;

        if (type == "init") {
            emit("{\"type\":\"ready\"}");
            continue;
        }

        if (type == "move") {
            const Json &board_json = msg["board"];
            const Json &rows_json = board_json["rows"];
            std::vector<std::string> rows;
            for (size_t i = 0; i < rows_json.arr.size(); ++i) rows.push_back(rows_json.arr[i].as_str());
            if (rows.empty()) {
                emit("{\"type\":\"move\",\"row\":-1,\"col\":-1}");
                continue;
            }
            Board board = board_from_rows(rows);
            char me = (msg["you"].as_int(1) == 1) ? 'B' : 'W';
            int mv = choose_move(board, me);
            if (mv < 0) {
                emit("{\"type\":\"move\",\"row\":-1,\"col\":-1}");
            } else {
                std::ostringstream os;
                os << "{\"type\":\"move\",\"row\":" << (mv / board.size) << ",\"col\":" << (mv % board.size) << "}";
                emit(os.str());
            }
            continue;
        }

        if (type == "end") {
            emit("{\"type\":\"bye\"}");
            return 0;
        }
    }
    return 0;
}
