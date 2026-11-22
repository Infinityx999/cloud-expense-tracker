from decimal import Decimal

from flask import current_app


def format_money(value) -> str:
    if value is None:
        value = Decimal("0")
    value = Decimal(value)
    sign = "-" if value < 0 else ""
    return f"{sign}{current_app.config['CURRENCY_SYMBOL']}{abs(value):,.2f}"


def register_filters(app):
    app.jinja_env.filters["money"] = format_money

    @app.context_processor
    def inject_globals():
        return {"currency_symbol": app.config["CURRENCY_SYMBOL"]}
