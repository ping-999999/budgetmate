import calendar
import datetime
import os
import re
from decimal import Decimal, ROUND_HALF_UP

from dotenv import load_dotenv
import mysql.connector
from mysql.connector import Error
from flask import Flask, flash, redirect, render_template, request, session, url_for

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "budgetmate-hackathon-secret-2026")

# ==============================================================================
# DATABASE CONFIGURATION — READS AUTOMATICALLY FROM .env
# ==============================================================================
DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": os.environ.get("MYSQL_PASSWORD", ""),
    "database": "budgetmate_db",
    "autocommit": False,
}

CATEGORIES = ["Food", "Travel", "Academics", "Misc"]

CATEGORY_KEYWORDS = {
    "Food": [
        "chai", "tea", "coffee", "pizza", "burger", "canteen", "mess", "lunch",
        "dinner", "breakfast", "snacks", "maggi", "biryani", "momos", "grocery",
        "groceries", "milk", "bread", "food", "swiggy", "zomato", "juice", "water",
        "samosa", "poha", "paratha", "paneer", "cold drink"
    ],
    "Travel": [
        "auto", "rickshaw", "cab", "uber", "ola", "rapido", "bus", "train",
        "metro", "petrol", "fuel", "fare", "ride", "ticket", "travel", "trip",
        "station", "airport"
    ],
    "Academics": [
        "print", "printout", "printouts", "xerox", "photocopy", "notebook",
        "pen", "book", "books", "lab", "record", "assignment", "stationary",
        "stationery", "file", "chart", "exam", "pdf", "binding", "notes"
    ],
    "Misc": [
        "detergent", "soap", "shampoo", "wifi", "recharge", "bill", "electricity",
        "medicine", "movie", "game", "rent", "broom", "bucket", "misc", "garbage"
    ]
}


def get_server_connection():
    """Connects to MySQL server without selecting a specific database."""
    return mysql.connector.connect(
        host=DB_CONFIG["host"],
        user=DB_CONFIG["user"],
        password=DB_CONFIG["password"],
    )


def get_db_connection():
    """Connects directly to budgetmate_db."""
    return mysql.connector.connect(
        host=DB_CONFIG["host"],
        user=DB_CONFIG["user"],
        password=DB_CONFIG["password"],
        database=DB_CONFIG["database"],
    )


def init_db():
    """Creates database, tables, and seeds 4 roommates + 6 realistic hostel expenses."""
    try:
        conn = get_server_connection()
        cursor = conn.cursor()
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{DB_CONFIG['database']}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Error as err:
        print(f"[CRITICAL] Could not connect to MySQL Server. Verify MySQL is running and .env password is correct: {err}")
        raise

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(100) NOT NULL UNIQUE,
            monthly_budget DECIMAL(10, 2) NOT NULL DEFAULT 5000.00,
            avatar_color VARCHAR(30) NOT NULL DEFAULT 'indigo'
        ) ENGINE=InnoDB;
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INT AUTO_INCREMENT PRIMARY KEY,
            payer_id INT NOT NULL,
            amount DECIMAL(10, 2) NOT NULL,
            description VARCHAR(255) NOT NULL,
            category VARCHAR(50) NOT NULL DEFAULT 'Misc',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (payer_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB;
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expense_splits (
            id INT AUTO_INCREMENT PRIMARY KEY,
            expense_id INT NOT NULL,
            user_id INT NOT NULL,
            share_amount DECIMAL(10, 2) NOT NULL,
            is_settled TINYINT(1) NOT NULL DEFAULT 0,
            FOREIGN KEY (expense_id) REFERENCES expenses(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB;
    """)
    conn.commit()

    cursor.execute("SELECT COUNT(*) AS count FROM users;")
    if cursor.fetchone()["count"] == 0:
        roommates = [
            ("Aarav", 5000.00, "indigo"),
            ("Priya", 5500.00, "emerald"),
            ("Rohan", 4500.00, "amber"),
            ("Ananya", 6000.00, "rose"),
        ]
        cursor.executemany(
            "INSERT INTO users (name, monthly_budget, avatar_color) VALUES (%s, %s, %s);",
            roommates,
        )
        conn.commit()

        cursor.execute("SELECT id, name FROM users;")
        user_map = {row["name"]: row["id"] for row in cursor.fetchall()}

        now = datetime.datetime.now()
        sample_expenses = [
            ("Rohan", 240.00, "Night canteen Maggi & chai", "Food", ["Aarav", "Priya", "Rohan", "Ananya"], 1),
            ("Priya", 120.00, "Auto fare from station to hostel", "Travel", ["Priya", "Ananya", "Aarav"], 2),
            ("Aarav", 480.00, "Domino's pizza during hackathon prep", "Food", ["Aarav", "Priya", "Rohan", "Ananya"], 3),
            ("Ananya", 160.00, "Lab record printouts & spiral binding", "Academics", ["Ananya", "Rohan"], 4),
            ("Aarav", 320.00, "Weekly hostel room groceries & milk", "Food", ["Aarav", "Priya", "Rohan", "Ananya"], 5),
            ("Rohan", 200.00, "Room detergent, handwash & garbage bags", "Misc", ["Aarav", "Priya", "Rohan", "Ananya"], 6),
        ]

        for payer_name, amount, desc, cat, participants, days_ago in sample_expenses:
            payer_id = user_map[payer_name]
            created_ts = now - datetime.timedelta(days=days_ago)
            cursor.execute(
                """
                INSERT INTO expenses (payer_id, amount, description, category, created_at)
                VALUES (%s, %s, %s, %s, %s);
                """,
                (payer_id, amount, desc, cat, created_ts.strftime("%Y-%m-%d %H:%M:%S")),
            )
            expense_id = cursor.lastrowid

            total_dec = Decimal(str(amount))
            count = len(participants)
            base_share = (total_dec / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            remainder = total_dec - (base_share * count)

            for idx, p_name in enumerate(participants):
                p_id = user_map[p_name]
                share = base_share + (remainder if idx == 0 else Decimal("0.00"))
                is_settled = 1 if p_id == payer_id else 0
                cursor.execute(
                    """
                    INSERT INTO expense_splits (expense_id, user_id, share_amount, is_settled)
                    VALUES (%s, %s, %s, %s);
                    """,
                    (expense_id, p_id, float(share), is_settled),
                )

        conn.commit()
        print("[INFO] Seeded 4 hostel roommates and 6 realistic sample expenses.")

    cursor.close()
    conn.close()


def infer_category(text: str) -> str:
    """Infers expense category from description keywords."""
    lower_text = text.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", lower_text):
                return category
    return "Misc"


def parse_natural_language_expense(text: str, users: list):
    """
    Parses natural language sentences such as:
    - "Rohan paid 300 for pizza with Aarav and Priya"
    - "Priya paid 120 for auto split equally"
    Returns (dict_result, error_message)
    """
    cleaned = text.strip()
    if not cleaned:
        return None, "Please enter an expense description."

    user_lookup = {u["name"].lower(): u for u in users}
    all_user_ids = [u["id"] for u in users]

    amount_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)", cleaned, re.IGNORECASE)
    if not amount_match:
        return None, "Could not detect an amount (e.g., '300' or '₹150')."

    amount = float(amount_match.group(1))
    if amount <= 0:
        return None, "Amount must be greater than zero."

    payer = None
    payer_verb_match = re.search(r"\b([a-zA-Z]+)\s+(?:paid|spent|gave|covered)\b", cleaned, re.IGNORECASE)
    if payer_verb_match:
        candidate = payer_verb_match.group(1).lower()
        if candidate in user_lookup:
            payer = user_lookup[candidate]

    if not payer:
        earliest_pos = len(cleaned) + 1
        for uname, uobj in user_lookup.items():
            match = re.search(rf"\b{re.escape(uname)}\b", cleaned, re.IGNORECASE)
            if match and match.start() < earliest_pos:
                earliest_pos = match.start()
                payer = uobj

    if not payer:
        valid_names = ", ".join(u["name"] for u in users)
        return None, f"Could not identify who paid. Mention one of: {valid_names}."

    lower_cleaned = cleaned.lower()
    participants = set()

    if any(word in lower_cleaned for word in ["everyone", "all", "equally", "equal", "roommates", "us"]):
        participants = set(all_user_ids)
    else:
        for uname, uobj in user_lookup.items():
            if re.search(rf"\b{re.escape(uname)}\b", lower_cleaned):
                participants.add(uobj["id"])

        participants.add(payer["id"])

        if len(participants) == 1:
            participants = set(all_user_ids)

    desc = cleaned
    desc = re.sub(
        r"^[a-zA-Z]+\s+(?:paid|spent|gave|covered)\s+(?:₹|rs\.?|inr)?\s*\d+(?:\.\d{1,2})?\s*(?:for|on)?\s*",
        "",
        desc,
        flags=re.IGNORECASE,
    )
    desc = re.sub(
        r"\b(?:with|between|among|split)\b.*$",
        "",
        desc,
        flags=re.IGNORECASE,
    ).strip(" .,!?-")

    if not desc:
        desc = "Shared hostel expense"
    else:
        desc = desc[0].upper() + desc[1:]

    category = infer_category(desc + " " + cleaned)

    return {
        "payer_id": payer["id"],
        "amount": amount,
        "description": desc,
        "category": category,
        "participant_ids": sorted(list(participants)),
    }, None


def save_expense_to_db(payer_id: int, amount: float, description: str, category: str, participant_ids: list):
    """Inserts an expense and its calculated splits into MySQL."""
    if not participant_ids:
        participant_ids = [payer_id]

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO expenses (payer_id, amount, description, category, created_at)
        VALUES (%s, %s, %s, %s, %s);
        """,
        (payer_id, amount, description, category, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    expense_id = cursor.lastrowid

    total_dec = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    count = len(participant_ids)
    base_share = (total_dec / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    remainder = total_dec - (base_share * count)

    for idx, uid in enumerate(participant_ids):
        share = base_share + (remainder if idx == 0 else Decimal("0.00"))
        is_settled = 1 if int(uid) == int(payer_id) else 0
        cursor.execute(
            """
            INSERT INTO expense_splits (expense_id, user_id, share_amount, is_settled)
            VALUES (%s, %s, %s, %s);
            """,
            (expense_id, int(uid), float(share), is_settled),
        )

    conn.commit()
    cursor.close()
    conn.close()


def calculate_simplified_settlements(users: list, unsettled_rows: list):
    """Computes net balances and simplifies debts into minimal transactions."""
    user_names = {u["id"]: u["name"] for u in users}
    net_balance = {u["id"]: Decimal("0.00") for u in users}

    for row in unsettled_rows:
        payer_id = row["payer_id"]
        debtor_id = row["debtor_id"]
        amt = Decimal(str(row["share_amount"]))
        if payer_id != debtor_id:
            net_balance[payer_id] += amt
            net_balance[debtor_id] -= amt

    debtors = []
    creditors = []
    for uid, bal in net_balance.items():
        bal = bal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if bal < Decimal("-0.01"):
            debtors.append([uid, -bal])
        elif bal > Decimal("0.01"):
            creditors.append([uid, bal])

    debtors.sort(key=lambda x: x[1], reverse=True)
    creditors.sort(key=lambda x: x[1], reverse=True)

    settlements = []
    i, j = 0, 0
    while i < len(debtors) and j < len(creditors):
        d_id, d_amt = debtors[i]
        c_id, c_amt = creditors[j]
        settle_amt = min(d_amt, c_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        settlements.append({
            "from_id": d_id,
            "from_name": user_names[d_id],
            "to_id": c_id,
            "to_name": user_names[c_id],
            "amount": float(settle_amt),
        })

        debtors[i][1] -= settle_amt
        creditors[j][1] -= settle_amt

        if debtors[i][1] <= Decimal("0.01"):
            i += 1
        if creditors[j][1] <= Decimal("0.01"):
            j += 1

    return settlements, {uid: float(bal) for uid, bal in net_balance.items()}


@app.route("/", methods=["GET"])
def index():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM users ORDER BY id ASC;")
    users = cursor.fetchall()

    active_user_id = session.get("active_user_id")
    if not active_user_id or not any(u["id"] == active_user_id for u in users):
        active_user_id = users[0]["id"]
        session["active_user_id"] = active_user_id

    active_user = next(u for u in users if u["id"] == active_user_id)

    cursor.execute("""
        SELECT e.id, e.payer_id, u.name AS payer_name, u.avatar_color,
               e.amount, e.description, e.category, e.created_at
        FROM expenses e
        JOIN users u ON e.payer_id = u.id
        ORDER BY e.created_at DESC, e.id DESC;
    """)
    expenses = cursor.fetchall()

    cursor.execute("""
        SELECT es.expense_id, es.user_id, u.name, es.share_amount, es.is_settled
        FROM expense_splits es
        JOIN users u ON es.user_id = u.id;
    """)
    all_splits = cursor.fetchall()

    splits_by_expense = {}
    for s in all_splits:
        splits_by_expense.setdefault(s["expense_id"], []).append(s)

    for exp in expenses:
        exp["splits"] = splits_by_expense.get(exp["id"], [])

    cursor.execute("""
        SELECT e.payer_id, es.user_id AS debtor_id, es.share_amount
        FROM expense_splits es
        JOIN expenses e ON es.expense_id = e.id
        WHERE es.is_settled = 0 AND es.user_id != e.payer_id;
    """)
    unsettled_rows = cursor.fetchall()
    settlements, net_balances = calculate_simplified_settlements(users, unsettled_rows)

    now = datetime.datetime.now()
    first_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    days_in_month = calendar.monthrange(now.year, now.month)[1]
    remaining_days = max(1, days_in_month - now.day + 1)

    cursor.execute("""
        SELECT COALESCE(SUM(es.share_amount), 0) AS total_spent
        FROM expense_splits es
        JOIN expenses e ON es.expense_id = e.id
        WHERE es.user_id = %s AND e.created_at >= %s;
    """, (active_user_id, first_of_month.strftime("%Y-%m-%d %H:%M:%S")))
    monthly_spent = float(cursor.fetchone()["total_spent"])

    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cursor.execute("""
        SELECT COALESCE(SUM(es.share_amount), 0) AS today_spent
        FROM expense_splits es
        JOIN expenses e ON es.expense_id = e.id
        WHERE es.user_id = %s AND e.created_at >= %s;
    """, (active_user_id, start_of_today.strftime("%Y-%m-%d %H:%M:%S")))
    today_spent = float(cursor.fetchone()["today_spent"])

    monthly_budget = float(active_user["monthly_budget"])
    remaining_budget = monthly_budget - monthly_spent
    safe_daily_limit = round(max(0.0, (remaining_budget + today_spent) / remaining_days), 2)
    ideal_daily_pace = round(monthly_budget / days_in_month, 2)
    budget_percent = min(100, round((monthly_spent / monthly_budget) * 100, 1)) if monthly_budget > 0 else 100

    ai_alert = None
    if remaining_budget < 0:
        ai_alert = {
            "level": "danger",
            "title": "Monthly Pocket-Money Exhausted!",
            "message": f"You've overspent your ₹{monthly_budget:,.0f} budget by ₹{abs(remaining_budget):,.0f}. Switch to mess meals & zero non-essential spends!"
        }
    elif today_spent > safe_daily_limit and safe_daily_limit > 0:
        over_by = today_spent - safe_daily_limit
        new_daily = max(0.0, remaining_budget / max(1, remaining_days - 1))
        ai_alert = {
            "level": "warning",
            "title": "Daily Pace Exceeded",
            "message": f"You spent ₹{today_spent:,.0f} today (₹{over_by:,.0f} over your ₹{safe_daily_limit:,.0f} safe limit). Cap spending at ₹{new_daily:,.0f}/day for the remaining {remaining_days - 1} days."
        }
    elif monthly_spent > (ideal_daily_pace * now.day * 1.15):
        ai_alert = {
            "level": "warning",
            "title": "Burn Rate Slightly High",
            "message": f"You've used {budget_percent}% of your monthly pocket money by Day {now.day}. Stick to ₹{safe_daily_limit:,.0f}/day to finish the month comfortably."
        }

    cursor.execute("""
        SELECT category, COALESCE(SUM(amount), 0) AS total
        FROM expenses
        GROUP BY category;
    """)
    cat_rows = {row["category"]: float(row["total"]) for row in cursor.fetchall()}
    category_totals = [cat_rows.get(cat, 0.0) for cat in CATEGORIES]
    total_group_spend = sum(category_totals)

    cursor.close()
    conn.close()

    return render_template(
        "index.html",
        users=users,
        active_user=active_user,
        expenses=expenses,
        settlements=settlements,
        net_balances=net_balances,
        monthly_budget=monthly_budget,
        monthly_spent=monthly_spent,
        remaining_budget=remaining_budget,
        today_spent=today_spent,
        safe_daily_limit=safe_daily_limit,
        remaining_days=remaining_days,
        budget_percent=budget_percent,
        ai_alert=ai_alert,
        categories=CATEGORIES,
        category_totals=category_totals,
        total_group_spend=total_group_spend,
    )


@app.route("/switch-user", methods=["POST"])
def switch_user():
    user_id = request.form.get("user_id", type=int)
    if user_id:
        session["active_user_id"] = user_id
    return redirect(url_for("index"))


@app.route("/update-budget", methods=["POST"])
def update_budget():
    user_id = session.get("active_user_id")
    new_budget = request.form.get("monthly_budget", type=float)
    if user_id and new_budget is not None and new_budget >= 100:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET monthly_budget = %s WHERE id = %s;", (new_budget, user_id))
        conn.commit()
        cursor.close()
        conn.close()
        flash(f"Monthly pocket-money budget updated to ₹{new_budget:,.0f}.", "success")
    else:
        flash("Please enter a valid budget amount (minimum ₹100).", "error")
    return redirect(url_for("index"))


@app.route("/quick-add", methods=["POST"])
def quick_add():
    prompt_text = request.form.get("nl_input", "").strip()
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users ORDER BY id ASC;")
    users = cursor.fetchall()
    cursor.close()
    conn.close()

    parsed, error = parse_natural_language_expense(prompt_text, users)
    if error:
        flash(error, "error")
        return redirect(url_for("index"))

    save_expense_to_db(
        payer_id=parsed["payer_id"],
        amount=parsed["amount"],
        description=parsed["description"],
        category=parsed["category"],
        participant_ids=parsed["participant_ids"],
    )

    payer_name = next(u["name"] for u in users if u["id"] == parsed["payer_id"])
    flash(
        f"AI Added: {payer_name} paid ₹{parsed['amount']:,.0f} for '{parsed['description']}' ({parsed['category']}) split among {len(parsed['participant_ids'])} roommates.",
        "success",
    )
    return redirect(url_for("index"))


@app.route("/add-expense", methods=["POST"])
def add_expense():
    payer_id = request.form.get("payer_id", type=int)
    amount = request.form.get("amount", type=float)
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "Misc")
    participant_ids = [int(uid) for uid in request.form.getlist("participants")]

    if not payer_id or not amount or amount <= 0 or not description:
        flash("Please fill in payer, valid amount, and description.", "error")
        return redirect(url_for("index"))

    if category not in CATEGORIES:
        category = "Misc"

    if not participant_ids:
        participant_ids = [payer_id]

    save_expense_to_db(payer_id, amount, description, category, participant_ids)
    flash(f"Added ₹{amount:,.0f} for '{description}' under {category}.", "success")
    return redirect(url_for("index"))


@app.route("/settle", methods=["POST"])
def settle_balance():
    from_id = request.form.get("from_id", type=int)
    to_id = request.form.get("to_id", type=int)
    from_name = request.form.get("from_name", "Roommate")
    to_name = request.form.get("to_name", "Roommate")
    amount = request.form.get("amount", type=float)

    if from_id and to_id:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE expense_splits es
            JOIN expenses e ON es.expense_id = e.id
            SET es.is_settled = 1
            WHERE es.is_settled = 0
              AND (
                  (e.payer_id = %s AND es.user_id = %s)
                  OR
                  (e.payer_id = %s AND es.user_id = %s)
              );
        """, (to_id, from_id, from_id, to_id))
        conn.commit()
        cursor.close()
        conn.close()
        flash(f"Settled! {from_name} paid ₹{amount:,.0f} to {to_name}.", "success")

    return redirect(url_for("index"))


@app.route("/delete-expense/<int:expense_id>", methods=["POST"])
def delete_expense(expense_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM expenses WHERE id = %s;", (expense_id,))
    conn.commit()
    cursor.close()
    conn.close()
    flash("Expense deleted.", "success")
    return redirect(url_for("index"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="127.0.0.1", port=5000)