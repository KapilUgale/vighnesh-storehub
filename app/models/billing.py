
from datetime import datetime
from decimal import Decimal

from app.extensions import db


class Invoice(db.Model):
    __tablename__ = "invoices"

    id = db.Column(db.Integer, primary_key=True)

    invoice_number = db.Column(
        db.String(50),
        unique=True,
        nullable=False,
        index=True
    )

    invoice_date = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    # Customer details saved with the invoice
    customer_name = db.Column(db.String(150), nullable=True)
    customer_phone = db.Column(db.String(20), nullable=True)
    customer_email = db.Column(db.String(150), nullable=True)
    customer_address = db.Column(db.Text, nullable=True)
    customer_state = db.Column(db.String(100), nullable=True)

    # GST settings
    gst_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Financial details
    subtotal = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    discount_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    taxable_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    cgst_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    sgst_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    igst_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    total_gst = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    grand_total = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # Payment details
    payment_method = db.Column(
        db.String(30),
        nullable=False,
        default="CASH"
    )

    amount_paid = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    balance_due = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    payment_status = db.Column(
        db.String(20),
        nullable=False,
        default="UNPAID"
    )

    # Invoice status
    status = db.Column(
        db.String(20),
        nullable=False,
        default="CONFIRMED"
    )

    notes = db.Column(db.Text, nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    items = db.relationship(
        "InvoiceItem",
        back_populates="invoice",
        cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Invoice {self.invoice_number}>"


class InvoiceItem(db.Model):
    __tablename__ = "invoice_items"

    id = db.Column(db.Integer, primary_key=True)

    invoice_id = db.Column(
        db.Integer,
        db.ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False
    )

    # Product reference can become NULL if the product is removed.
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True
    )

    # Product information snapshot
    product_name = db.Column(
        db.String(150),
        nullable=False
    )

    product_sku = db.Column(
        db.String(100),
        nullable=True
    )

    quantity = db.Column(
        db.Integer,
        nullable=False
    )

    selling_price = db.Column(
        db.Numeric(12, 2),
        nullable=False
    )

    gst_rate = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # Line calculation
    taxable_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    cgst_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    sgst_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    igst_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    total_gst = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    line_total = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    invoice = db.relationship(
        "Invoice",
        back_populates="items"
    )

    product = db.relationship("Product")

    def __repr__(self):
        return f"<InvoiceItem {self.product_name}>"
