"""Static reference data for the SIMULATED banking catalogue (Pakistan-flavoured, PKR)."""

EXPENSE_CATEGORIES = ["bills", "transfers", "shopping", "food", "transport", "mobile",
                      "education", "health", "entertainment", "savings", "other"]

BILLERS = {
    "electricity": ["LESCO", "IESCO", "K-Electric", "MEPCO", "PESCO"],
    "gas": ["SNGPL", "SSGC"],
    "water": ["WASA Lahore", "KWSB Karachi", "WASA Rawalpindi"],
    "internet": ["PTCL", "StormFiber", "Nayatel", "Wateen"],
    "education": ["University Tuition Fee", "College Fee", "School Monthly Fee"],
    "postpaid": ["Jazz Postpaid", "Zong Postpaid", "Ufone Postpaid", "Telenor Postpaid"],
}
BILL_LABELS = {"electricity": "Electricity", "gas": "Gas", "water": "Water", "internet": "Internet",
               "education": "Education fee", "postpaid": "Mobile postpaid"}
BILL_ICONS = {"electricity": "bi-lightning-charge", "gas": "bi-fire", "water": "bi-droplet",
              "internet": "bi-wifi", "education": "bi-mortarboard", "postpaid": "bi-phone"}
BILL_ANALYTICS_CATEGORY = {"education": "education"}   # everything else -> "bills"

OPERATORS = {
    "Jazz": {"prefixes": ["0300", "0301", "0302", "0303", "0304", "0305", "0306", "0307", "0308", "0309"],
             "packages": [("Daily Social Pack", 40), ("Weekly Mega Pack", 250), ("Monthly Data Pack 30GB", 900)]},
    "Zong": {"prefixes": ["0310", "0311", "0312", "0313", "0314", "0315", "0316", "0317", "0318", "0319"],
             "packages": [("Daily Surf Pack", 35), ("Weekly Data Pack", 230), ("Monthly Data Pack 25GB", 850)]},
    "Ufone": {"prefixes": ["0330", "0331", "0332", "0333", "0334", "0335", "0336", "0337"],
              "packages": [("Daily Super Card", 30), ("Weekly Super Card", 210), ("Monthly Super Card", 800)]},
    "Telenor": {"prefixes": ["0340", "0341", "0342", "0343", "0344", "0345", "0346", "0347", "0348", "0349"],
                "packages": [("Daily Internet Pack", 38), ("Weekly Internet Pack", 240), ("Monthly Internet Pack", 880)]},
}
RECHARGE_AMOUNTS = [100, 200, 300, 500, 1000]

# Demo merchant QR codes for the simulated scanner. They are NOT real merchants.
DEMO_MERCHANTS = [
    {"id": "M-1001", "name": "Metro Grocers (demo)", "category": "shopping"},
    {"id": "M-1002", "name": "Karahi House (demo)", "category": "food"},
    {"id": "M-1003", "name": "City Pharmacy (demo)", "category": "health"},
    {"id": "M-1004", "name": "Quick Fuel Station (demo)", "category": "transport"},
]

PAKISTAN_BANKS = ["HBL (simulated)", "UBL (simulated)", "MCB (simulated)", "Meezan (simulated)",
                  "Allied (simulated)", "Bank Alfalah (simulated)", "Askari (simulated)"]

COMPLAINT_CATEGORIES = ["Transaction issue", "Card issue", "Bill payment", "Account access",
                        "Security concern", "Other"]

FAQ = [
    ("Is this a real bank?", "No. This is an academic prototype. Every balance, transfer, bill and card is simulated."),
    ("What does behavioural monitoring collect?", "Only timing numbers such as the gap between key presses and clicks. Never the keys you typed, passwords, PINs or form values."),
    ("Why was I asked to verify?", "Your interaction pattern differed from usual. That is an unusual-pattern signal, not proof of fraud. Enter the one-time code to continue."),
    ("How do I get my verification code?", "In this demo the simulated SMS appears on screen when verification is requested. A real deployment would send it to your phone."),
    ("What is the transaction PIN?", "A demo 4-digit PIN you set at registration. Do not reuse a real banking PIN."),
]
