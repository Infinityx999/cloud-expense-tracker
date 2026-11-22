INCOME = "income"
EXPENSE = "expense"
TRANSACTION_TYPES = (INCOME, EXPENSE)

EXPENSE_CATEGORIES = [
    "Food",
    "Shopping",
    "Transportation",
    "Entertainment",
    "Bills",
    "Healthcare",
    "Education",
    "Rent",
    "Travel",
    "Other",
]

INCOME_CATEGORIES = [
    "Salary",
    "Freelance",
    "Investment",
    "Gift",
    "Refund",
    "Other",
]

ALL_CATEGORIES = sorted(set(EXPENSE_CATEGORIES) | set(INCOME_CATEGORIES))

CATEGORIES_BY_TYPE = {INCOME: INCOME_CATEGORIES, EXPENSE: EXPENSE_CATEGORIES}

ALLOWED_RECEIPT_EXTENSIONS = {"jpg", "jpeg", "png", "pdf"}

# Budget status keys
STATUS_NONE = "none"
STATUS_SAFE = "safe"
STATUS_WARNING = "warning"
STATUS_EXCEEDED = "exceeded"
