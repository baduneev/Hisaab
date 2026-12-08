"""Nepal VAT for internal records: 13% worked out on the bill's taxable total, as on a paper VAT bill."""
from decimal import Decimal, ROUND_HALF_UP

RATE = Decimal("13")
ALLOWED_RATES = {Decimal("0"), RATE}
CENT = Decimal("0.01")


def _money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _share(total, weights):
    """Split `total` in proportion to `weights`, rounded to paisa, with the remainder on the largest weight."""
    whole = sum(weights, Decimal("0"))
    if not whole:
        return [Decimal("0.00") for _ in weights]
    parts = [_money(total * w / whole) for w in weights]
    biggest = max(range(len(weights)), key=lambda i: weights[i])
    parts[biggest] += _money(total) - sum(parts, Decimal("0"))
    return parts


def split_vat(amounts, rates, inclusive):
    """Return (net, tax) per line. `amounts` are qty × price − discount; VAT-inclusive when `inclusive`."""
    amounts = [_money(a) for a in amounts]
    result = [(a, Decimal("0.00")) for a in amounts]
    taxed = [i for i, rate in enumerate(rates) if rate == RATE]
    if not taxed:
        return result
    weights = [amounts[i] for i in taxed]
    gross = sum(weights, Decimal("0"))
    if inclusive:
        taxable = _money(gross * 100 / (100 + RATE))
        for i, net in zip(taxed, _share(taxable, weights)):
            result[i] = (net, amounts[i] - net)
    else:
        vat = _money(gross * RATE / 100)
        for i, tax in zip(taxed, _share(vat, weights)):
            result[i] = (amounts[i], tax)
    return result
