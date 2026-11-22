from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import DecimalField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, NumberRange, Regexp

from ..constants import EXPENSE_CATEGORIES

OVERALL = "__overall__"


class BudgetForm(FlaskForm):
    month = StringField("Month", validators=[DataRequired(), Regexp(r"^\d{4}-(0[1-9]|1[0-2])$",
                                                                   message="Use the YYYY-MM format.")])
    category = SelectField(
        "Applies to",
        choices=[(OVERALL, "Overall monthly budget")] + [(c, f"Category: {c}") for c in EXPENSE_CATEGORIES],
        default=OVERALL,
    )
    monthly_limit = DecimalField(
        "Monthly limit", places=2,
        validators=[DataRequired(message="Enter a budget amount."),
                    NumberRange(min=Decimal("1"), max=Decimal("9999999999.99"),
                                message="Budget must be at least 1.")],
    )
    submit = SubmitField("Save budget")
