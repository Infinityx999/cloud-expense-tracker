from datetime import date, timedelta
from decimal import Decimal

from flask_wtf import FlaskForm
from flask_wtf.file import FileField
from wtforms import BooleanField, DateField, DecimalField, RadioField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, Optional, ValidationError

from ..constants import ALL_CATEGORIES, CATEGORIES_BY_TYPE, EXPENSE, INCOME


class TransactionForm(FlaskForm):
    transaction_type = RadioField(
        "Type", choices=[(EXPENSE, "Expense"), (INCOME, "Income")], default=EXPENSE, validators=[DataRequired()]
    )
    amount = DecimalField(
        "Amount", places=2,
        validators=[DataRequired(message="Enter an amount."),
                    NumberRange(min=Decimal("0.01"), max=Decimal("9999999999.99"),
                                message="Amount must be greater than 0.")],
    )
    category = SelectField("Category", choices=[(c, c) for c in ALL_CATEGORIES], validators=[DataRequired()])
    transaction_date = DateField("Date", default=date.today, validators=[DataRequired()])
    note = StringField("Note", validators=[Optional(), Length(max=255)])
    receipt = FileField("Receipt (JPG, PNG or PDF)")
    remove_receipt = BooleanField("Remove current receipt")
    submit = SubmitField("Save transaction")

    def validate_category(self, field):
        allowed = CATEGORIES_BY_TYPE.get(self.transaction_type.data, [])
        if field.data not in allowed:
            kind = "an income" if self.transaction_type.data == INCOME else "an expense"
            raise ValidationError(f"'{field.data}' is not {kind} category.")

    def validate_transaction_date(self, field):
        if field.data and field.data > date.today() + timedelta(days=366):
            raise ValidationError("Date is too far in the future.")
        if field.data and field.data.year < 2000:
            raise ValidationError("Date must be in the year 2000 or later.")
