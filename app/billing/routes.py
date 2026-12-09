from sqlalchemy import or_
import uuid
from io import BytesIO
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_file,
    abort
)

from flask_login import login_required
from sqlalchemy.exc import SQLAlchemyError

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)

from app.extensions import db
from app.models import Product, StockMovement, Invoice, InvoiceItem
from app.billing import billing_bp


CENT = Decimal("0.01")
ZERO = Decimal("0.00")
STORE_STATE = "Maharashtra"


def money(value):
    """Convert a value to a two-decimal-place Decimal."""
    return Decimal(str(value)).quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )


def parse_money(value, field_name):
    try:
        amount = money(value)

        if not amount.is_finite() or amount < ZERO:
            raise ValueError

        return amount

    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"Please enter a valid {field_name}.")


def calculate_gst(taxable_amount, gst_rate, gst_enabled, same_state):
    if not gst_enabled or gst_rate <= 0:
        return ZERO, ZERO, ZERO

    total_gst = money(
        taxable_amount * gst_rate / Decimal("100")
    )

    if same_state:
        cgst = money(total_gst / Decimal("2"))
        sgst = total_gst - cgst
        igst = ZERO
    else:
        cgst = ZERO
        sgst = ZERO
        igst = total_gst

    return cgst, sgst, igst


# ==========================================
# CREATE INVOICE
# ==========================================

@billing_bp.route("/create", methods=["GET", "POST"])
@login_required
def create_invoice():

    products = Product.query.filter_by(
        is_active=True
    ).order_by(Product.name.asc()).all()

    if request.method == "GET":
        return render_template(
            "billing/create.html",
            products=products
        )

    try:
        # ----------------------------------
        # CUSTOMER DETAILS
        # ----------------------------------

        customer_name = request.form.get(
            "customer_name", ""
        ).strip()

        customer_phone = request.form.get(
            "customer_phone", ""
        ).strip()

        customer_email = request.form.get(
            "customer_email", ""
        ).strip()

        customer_address = request.form.get(
            "customer_address", ""
        ).strip()

        customer_state = request.form.get(
            "customer_state", STORE_STATE
        ).strip()

        if not customer_state:
            customer_state = STORE_STATE

        # ----------------------------------
        # GST AND PAYMENT SETTINGS
        # ----------------------------------

        gst_enabled = (
            request.form.get("gst_enabled") == "on"
        )

        same_state = (
            customer_state.casefold() == STORE_STATE.casefold()
        )

        payment_method = request.form.get(
            "payment_method", "CASH"
        ).strip().upper()

        allowed_methods = [
            "CASH",
            "UPI",
            "CARD",
            "BANK TRANSFER"
        ]

        if payment_method not in allowed_methods:
            raise ValueError("Invalid payment method.")

        discount_amount = parse_money(
            request.form.get("discount_amount", "0"),
            "discount"
        )

        amount_paid = parse_money(
            request.form.get("amount_paid", "0"),
            "paid amount"
        )

        # ----------------------------------
        # PRODUCT DETAILS
        # ----------------------------------

        product_ids = request.form.getlist("product_id[]")
        quantities = request.form.getlist("quantity[]")
        selling_prices = request.form.getlist("selling_price[]")

        if not product_ids:
            raise ValueError("Please add at least one product.")

        if not (
            len(product_ids)
            == len(quantities)
            == len(selling_prices)
        ):
            raise ValueError("Invalid invoice product details.")

        # Aggregate quantities so duplicate rows cannot
        # accidentally bypass the available-stock check.
        requested_quantities = {}

        invoice_rows = []

        for product_id_raw, quantity_raw, price_raw in zip(
            product_ids,
            quantities,
            selling_prices
        ):

            try:
                product_id = int(product_id_raw)
                quantity = int(quantity_raw)
            except (ValueError, TypeError):
                raise ValueError("Invalid product or quantity.")

            if quantity <= 0:
                raise ValueError("Product quantity must be greater than zero.")

            selling_price = parse_money(
                price_raw,
                "selling price"
            )

            if selling_price <= ZERO:
                raise ValueError("Selling price must be greater than zero.")

            requested_quantities[product_id] = (
                requested_quantities.get(product_id, 0) + quantity
            )

            invoice_rows.append({
                "product_id": product_id,
                "quantity": quantity,
                "selling_price": selling_price
            })

        # ----------------------------------
        # LOCK AND VALIDATE STOCK
        # ----------------------------------

        locked_products = {}

        for product_id, total_quantity in requested_quantities.items():

            product = Product.query.filter_by(
                id=product_id,
                is_active=True
            ).with_for_update().first()

            if not product:
                raise ValueError(
                    "One of the selected products is unavailable."
                )

            if product.quantity < total_quantity:
                raise ValueError(
                    f"Insufficient stock for {product.name}. "
                    f"Available: {product.quantity}, "
                    f"Requested: {total_quantity}."
                )

            locked_products[product_id] = product

        # ----------------------------------
        # CALCULATE SUBTOTAL
        # ----------------------------------

        subtotal = ZERO

        for row in invoice_rows:
            row["line_subtotal"] = money(
                row["selling_price"] * row["quantity"]
            )
            subtotal += row["line_subtotal"]

        subtotal = money(subtotal)

        if discount_amount > subtotal:
            raise ValueError(
                "Discount cannot be greater than the subtotal."
            )

        taxable_amount = money(subtotal - discount_amount)

        # ----------------------------------
        # CREATE INVOICE
        # ----------------------------------

        invoice = Invoice(
            invoice_number=f"TEMP-{uuid.uuid4().hex}",
            invoice_date=datetime.utcnow(),
            customer_name=customer_name or "Walk-in Customer",
            customer_phone=customer_phone or None,
            customer_email=customer_email or None,
            customer_address=customer_address or None,
            customer_state=customer_state,
            gst_enabled=gst_enabled,
            subtotal=subtotal,
            discount_amount=discount_amount,
            taxable_amount=taxable_amount,
            payment_method=payment_method,
            notes=request.form.get("notes", "").strip() or None,
            status="CONFIRMED"
        )

        db.session.add(invoice)
        db.session.flush()

        invoice.invoice_number = (
            f"INV-{datetime.utcnow():%Y%m%d}-{invoice.id:06d}"
        )

        # ----------------------------------
        # DISTRIBUTE DISCOUNT ACROSS ITEMS
        # ----------------------------------

        total_cgst = ZERO
        total_sgst = ZERO
        total_igst = ZERO
        total_tax = ZERO

        allocated_discount = ZERO

        for index, row in enumerate(invoice_rows):

            product = locked_products[row["product_id"]]

            if index == len(invoice_rows) - 1:
                line_discount = money(
                    discount_amount - allocated_discount
                )
            else:
                line_discount = money(
                    discount_amount
                    * row["line_subtotal"]
                    / subtotal
                ) if subtotal > ZERO else ZERO

                allocated_discount += line_discount

            line_taxable = money(
                row["line_subtotal"] - line_discount
            )

            gst_rate = money(product.gst_rate or ZERO)

            cgst, sgst, igst = calculate_gst(
                line_taxable,
                gst_rate,
                gst_enabled,
                same_state
            )

            line_gst = money(cgst + sgst + igst)

            line_total = money(line_taxable + line_gst)

            item = InvoiceItem(
                invoice_id=invoice.id,
                product_id=product.id,
                product_name=product.name,
                product_sku=product.sku,
                quantity=row["quantity"],
                selling_price=row["selling_price"],
                gst_rate=gst_rate,
                taxable_amount=line_taxable,
                cgst_amount=cgst,
                sgst_amount=sgst,
                igst_amount=igst,
                total_gst=line_gst,
                line_total=line_total
            )

            db.session.add(item)

            total_cgst += cgst
            total_sgst += sgst
            total_igst += igst
            total_tax += line_gst

            # Reduce inventory.
            product.quantity -= row["quantity"]

            # Record stock movement.
            movement = StockMovement(
                product_id=product.id,
                movement_type="OUT",
                quantity=row["quantity"],
                reference=invoice.invoice_number,
                note=f"Sale through invoice {invoice.invoice_number}"
            )

            db.session.add(movement)

        # ----------------------------------
        # FINAL TOTALS
        # ----------------------------------

        invoice.cgst_amount = money(total_cgst)
        invoice.sgst_amount = money(total_sgst)
        invoice.igst_amount = money(total_igst)
        invoice.total_gst = money(total_tax)

        invoice.grand_total = money(
            taxable_amount + invoice.total_gst
        )

        if amount_paid > invoice.grand_total:
            raise ValueError(
                "Paid amount cannot exceed the invoice total."
            )

        invoice.amount_paid = amount_paid

        invoice.balance_due = money(
            invoice.grand_total - amount_paid
        )

        if invoice.balance_due == ZERO:
            invoice.payment_status = "PAID"
        elif amount_paid > ZERO:
            invoice.payment_status = "PARTIAL"
        else:
            invoice.payment_status = "UNPAID"

        db.session.commit()

        flash(
            f"Invoice {invoice.invoice_number} created successfully!",
            "success"
        )

        return redirect(
            url_for(
                "billing.invoice_pdf",
                invoice_id=invoice.id
            )
        )

    except ValueError as error:
        db.session.rollback()
        flash(str(error), "danger")

    except SQLAlchemyError:
        db.session.rollback()
        flash(
            "Database error while creating invoice. Please try again.",
            "danger"
        )

    except Exception:
        db.session.rollback()
        raise

    return redirect(url_for("billing.create_invoice"))


# ==========================================
# INVOICE HISTORY
# ==========================================

@billing_bp.route("/")
@login_required
def invoices():

    search = request.args.get("search", "").strip()

    query = Invoice.query

    if search:
        query = query.filter(
        or_(
                Invoice.invoice_number.ilike(f"%{search}%"),
                Invoice.customer_name.ilike(f"%{search}%"),
                Invoice.customer_phone.ilike(f"%{search}%")
            )
        )

    invoices = query.order_by(
        Invoice.invoice_date.desc()
    ).paginate(
        page=request.args.get("page", 1, type=int),
        per_page=15,
        error_out=False
    )

    return render_template(
        "billing/invoices.html",
        invoices=invoices,
        search=search
    )


# ==========================================
# DOWNLOAD PDF INVOICE
# ==========================================

@billing_bp.route("/<int:invoice_id>/pdf")
@login_required
def invoice_pdf(invoice_id):

    invoice = db.session.get(Invoice, invoice_id)

    if not invoice:
        abort(404)

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm
    )

    styles = getSampleStyleSheet()
    story = []

    story.append(
        Paragraph(
            "<b>VIGHNESH STOREHUB</b>",
            styles["Title"]
        )
    )

    story.append(
        Paragraph(
            "TAX INVOICE" if invoice.gst_enabled else "SALES INVOICE",
            styles["Heading2"]
        )
    )

    story.append(Spacer(1, 8))

    invoice_info = [
        ["Invoice Number", invoice.invoice_number],
        [
            "Invoice Date",
            invoice.invoice_date.strftime("%d-%m-%Y %I:%M %p")
        ],
        ["Customer", invoice.customer_name or "Walk-in Customer"],
        ["Phone", invoice.customer_phone or "-"],
        ["Email", invoice.customer_email or "-"],
        ["Address", invoice.customer_address or "-"],
        ["Customer State", invoice.customer_state or "-"]
    ]

    info_table = Table(invoice_info, colWidths=[40 * mm, 120 * mm])

    info_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6)
    ]))

    story.append(info_table)
    story.append(Spacer(1, 12))

    item_data = [[
        "Product",
        "Qty",
        "Price",
        "GST %",
        "Taxable",
        "GST",
        "Total"
    ]]

    for item in invoice.items:
        item_data.append([
            item.product_name,
            str(item.quantity),
            f"Rs. {item.selling_price:.2f}",
            f"{item.gst_rate:.2f}%",
            f"Rs. {item.taxable_amount:.2f}",
            f"Rs. {item.total_gst:.2f}",
            f"Rs. {item.line_total:.2f}"
        ])

    item_table = Table(
        item_data,
        repeatRows=1,
        colWidths=[
            38 * mm,
            12 * mm,
            23 * mm,
            17 * mm,
            25 * mm,
            20 * mm,
            25 * mm
        ]
    )

    item_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#243447")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("PADDING", (0, 0), (-1, -1), 5)
    ]))

    story.append(item_table)
    story.append(Spacer(1, 12))

    tax_label = (
        "CGST + SGST"
        if invoice.cgst_amount or invoice.sgst_amount
        else "IGST"
    )

    totals_data = [
        ["Subtotal", f"Rs. {invoice.subtotal:.2f}"],
        ["Discount", f"Rs. {invoice.discount_amount:.2f}"],
        ["Taxable Amount", f"Rs. {invoice.taxable_amount:.2f}"]
    ]

    if invoice.gst_enabled:
        if invoice.cgst_amount or invoice.sgst_amount:
            totals_data.append([
                "CGST",
                f"Rs. {invoice.cgst_amount:.2f}"
            ])
            totals_data.append([
                "SGST",
                f"Rs. {invoice.sgst_amount:.2f}"
            ])
        else:
            totals_data.append([
                "IGST",
                f"Rs. {invoice.igst_amount:.2f}"
            ])

    totals_data.extend([
        ["Total GST", f"Rs. {invoice.total_gst:.2f}"],
        ["GRAND TOTAL", f"Rs. {invoice.grand_total:.2f}"],
        ["Payment Method", invoice.payment_method],
        ["Amount Paid", f"Rs. {invoice.amount_paid:.2f}"],
        ["Balance Due", f"Rs. {invoice.balance_due:.2f}"],
        ["Payment Status", invoice.payment_status]
    ])

    totals_table = Table(
        totals_data,
        colWidths=[55 * mm, 45 * mm],
        hAlign="RIGHT"
    )

    totals_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("PADDING", (0, 0), (-1, -1), 6),
        ("BACKGROUND", (0, -5), (-1, -5), colors.whitesmoke)
    ]))

    story.append(totals_table)
    story.append(Spacer(1, 20))

    story.append(
        Paragraph(
            "Thank you for shopping with Vighnesh StoreHub!",
            styles["Normal"]
        )
    )

    document.build(story)

    buffer.seek(0)

    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{invoice.invoice_number}.pdf"
    )
