
from flask import Blueprint, render_template, request, redirect, url_for, flash
from sqlalchemy import or_, func
from app import db
from app.models.inventory import Category, Product, StockMovement

inventory_bp = Blueprint(
    "inventory",
    __name__,
    url_prefix="/inventory"
)


@inventory_bp.route("/")
def index():
    total_products = Product.query.count()
    total_categories = Category.query.count()

    total_stock = db.session.query(
        func.coalesce(func.sum(Product.quantity), 0)
    ).scalar()

    low_stock = Product.query.filter(
        Product.quantity <= Product.min_stock
    ).count()

    recent_products = Product.query.order_by(
        Product.created_at.desc()
    ).limit(5).all()

    low_stock_products = Product.query.filter(
        Product.quantity <= Product.min_stock
    ).limit(5).all()

    return render_template(
        "inventory/index.html",
        total_products=total_products,
        total_categories=total_categories,
        total_stock=total_stock,
        low_stock=low_stock,
        recent_products=recent_products,
        low_stock_products=low_stock_products
    )


@inventory_bp.route("/products")
def products():
    search = request.args.get("search", "").strip()
    category_id = request.args.get("category", "").strip()

    query = Product.query

    if search:
        query = query.filter(
            or_(
                Product.name.ilike(f"%{search}%"),
                Product.sku.ilike(f"%{search}%")
            )
        )

    if category_id:
        query = query.filter(
            Product.category_id == category_id
        )

    all_products = query.order_by(Product.id.desc()).all()
    categories = Category.query.order_by(Category.name).all()

    return render_template(
        "inventory/products.html",
        products=all_products,
        categories=categories,
        search=search,
        selected_category=category_id
    )


@inventory_bp.route("/products/add", methods=["GET", "POST"])
def add_product():

    categories = Category.query.order_by(Category.name).all()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        sku = request.form.get("sku", "").strip()
        category_id = request.form.get("category_id")
        description = request.form.get("description", "").strip()

        try:
            price = float(request.form.get("price", 0))
            quantity = int(request.form.get("quantity", 0))
            min_stock = int(request.form.get("min_stock", 5))

            if not name or not sku:
                raise ValueError("Product name and SKU are required.")

            if price < 0 or quantity < 0 or min_stock < 0:
                raise ValueError("Values cannot be negative.")

            if not category_id:
                raise ValueError("Please select a category.")

            if Product.query.filter_by(sku=sku).first():
                raise ValueError("This SKU already exists.")

            category = db.session.get(Category, int(category_id))

            if not category:
                raise ValueError("Selected category does not exist.")

            product = Product(
                name=name,
                sku=sku,
                category_id=category.id,
                description=description,
                price=price,
                quantity=quantity,
                min_stock=min_stock
            )

            db.session.add(product)
            db.session.flush()

            if quantity > 0:
                movement = StockMovement(
                    product_id=product.id,
                    movement_type="IN",
                    quantity=quantity,
                    note="Initial stock"
                )
                db.session.add(movement)

            db.session.commit()

            flash("Product added successfully!", "success")
            return redirect(url_for("inventory.products"))

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")

        except Exception:
            db.session.rollback()
            flash("Unable to add product. Please check your data.", "danger")

    return render_template(
        "inventory/add_product.html",
        categories=categories
    )


@inventory_bp.route("/products/delete/<int:product_id>", methods=["POST"])
def delete_product(product_id):

    product = db.session.get(Product, product_id)

    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("inventory.products"))

    if StockMovement.query.filter_by(product_id=product_id).first():
        flash(
            "This product has stock history and cannot be deleted.",
            "warning"
        )
        return redirect(url_for("inventory.products"))

    try:
        db.session.delete(product)
        db.session.commit()
        flash("Product deleted successfully!", "success")

    except Exception:
        db.session.rollback()
        flash("Unable to delete product.", "danger")

    return redirect(url_for("inventory.products"))
