from datetime import datetime, timedelta
from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import Product, StockMovement
from app.inventory import inventory_bp


@inventory_bp.route("/stock", methods=["GET"])
@login_required
def stock():
    # Get active products for the dropdown
    products = Product.query.filter_by(
        is_active=True
    ).order_by(Product.name.asc()).all()

    # Get latest stock movements
    movements = StockMovement.query.order_by(
        StockMovement.created_at.desc()
    ).limit(100).all()

    # Stock summary
    total_products = Product.query.filter_by(
        is_active=True
    ).count()

    low_stock_count = Product.query.filter(
        Product.is_active == True,
        Product.quantity <= Product.reorder_level
    ).count()

    total_stock_units = db.session.query(
        db.func.sum(Product.quantity)
    ).filter_by(is_active=True).scalar() or 0

    return render_template(
        "inventory/stock.html",
        products=products,
        movements=movements,
        total_products=total_products,
        low_stock_count=low_stock_count,
        total_stock_units=total_stock_units
    )


@inventory_bp.route("/stock/add", methods=["POST"])
@login_required
def add_stock_movement():

    product_id = request.form.get("product_id", type=int)
    movement_type = request.form.get("movement_type", "").strip().upper()
    quantity = request.form.get("quantity", type=int)
    reference = request.form.get("reference", "").strip()
    note = request.form.get("note", "").strip()

    # Validate product
    product = db.session.get(Product, product_id)

    if not product or not product.is_active:
        flash("Please select a valid product.", "danger")
        return redirect(url_for("inventory.stock"))

    # Validate movement type
    if movement_type not in ["IN", "OUT"]:
        flash("Invalid stock movement type.", "danger")
        return redirect(url_for("inventory.stock"))

    # Validate quantity
    if quantity is None or quantity <= 0:
        flash("Quantity must be greater than zero.", "danger")
        return redirect(url_for("inventory.stock"))

    # Check available stock for stock-out
    if movement_type == "OUT" and quantity > product.quantity:
        flash(
            f"Insufficient stock! Available quantity: {product.quantity}",
            "danger"
        )
        return redirect(url_for("inventory.stock"))

    try:
        # Update product quantity
        if movement_type == "IN":
            product.quantity += quantity
        else:
            product.quantity -= quantity

        # Create stock movement record
        movement = StockMovement(
            product_id=product.id,
            movement_type=movement_type,
            quantity=quantity,
            reference=reference or None,
            note=note or None
        )

        db.session.add(movement)
        db.session.commit()

        if movement_type == "IN":
            flash(
                f"{quantity} units added to {product.name} successfully!",
                "success"
            )
        else:
            flash(
                f"{quantity} units removed from {product.name} successfully!",
                "success"
            )

    except SQLAlchemyError:
        db.session.rollback()
        flash("Unable to update stock. Please try again.", "danger")

    return redirect(url_for("inventory.stock"))




# ==========================================
# LOW STOCK ALERTS
# ==========================================

@inventory_bp.route("/low-stock", methods=["GET"])
@login_required
def low_stock():

    products = Product.query.filter(
        Product.is_active == True,
        Product.quantity <= Product.reorder_level
    ).order_by(Product.quantity.asc()).all()

    return render_template(
        "inventory/low_stock.html",
        products=products
    )


# ==========================================
# STOCK REPORTS
# ==========================================

@inventory_bp.route("/reports", methods=["GET"])
@login_required
def reports():

    active_products = Product.query.filter_by(
        is_active=True
    ).all()

    total_products = len(active_products)

    total_stock_units = sum(
        product.quantity for product in active_products
    )

    inventory_value = sum(
        (
            product.purchase_price * product.quantity
            for product in active_products
        ),
        start=0
    )

    low_stock_count = Product.query.filter(
        Product.is_active == True,
        Product.quantity <= Product.reorder_level
    ).count()

    stock_in_total = db.session.query(
        db.func.coalesce(db.func.sum(StockMovement.quantity), 0)
    ).filter(
        StockMovement.movement_type == "IN"
    ).scalar()

    stock_out_total = db.session.query(
        db.func.coalesce(db.func.sum(StockMovement.quantity), 0)
    ).filter(
        StockMovement.movement_type == "OUT"
    ).scalar()

    thirty_days_ago = datetime.utcnow() - timedelta(days=30)

    recent_movements = StockMovement.query.filter(
        StockMovement.created_at >= thirty_days_ago
    ).order_by(
        StockMovement.created_at.desc()
    ).limit(20).all()

    return render_template(
        "inventory/reports.html",
        total_products=total_products,
        total_stock_units=total_stock_units,
        inventory_value=inventory_value,
        low_stock_count=low_stock_count,
        stock_in_total=stock_in_total,
        stock_out_total=stock_out_total,
        recent_movements=recent_movements
    )

