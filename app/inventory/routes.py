from decimal import Decimal, InvalidOperation

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from flask_login import login_required
from sqlalchemy import or_

from app.extensions import db
from app.models import Product, Category, StockMovement
from app.inventory import inventory_bp


# ==========================================
# INVENTORY DASHBOARD
# ==========================================

@inventory_bp.route("/")
@login_required
def index():

    search = request.args.get("search", "").strip()
    page = request.args.get("page", 1, type=int)

    query = Product.query.filter_by(is_active=True)

    if search:
        query = query.outerjoin(Category).filter(
            or_(
                Product.name.ilike(f"%{search}%"),
                Product.sku.ilike(f"%{search}%"),
                Product.barcode.ilike(f"%{search}%"),
                Category.name.ilike(f"%{search}%")
            )
        )

    products = query.order_by(
        Product.id.desc()
    ).paginate(
        page=page,
        per_page=10,
        error_out=False
    )

    total_products = Product.query.filter_by(
        is_active=True
    ).count()

    low_stock = Product.query.filter(
        Product.is_active.is_(True),
        Product.quantity <= Product.reorder_level
    ).count()

    categories = Category.query.count()

    return render_template(
        "inventory/index.html",
        products=products,
        total_products=total_products,
        low_stock=low_stock,
        categories=categories,
        search=search
    )


# ==========================================
# ADD PRODUCT
# ==========================================

@inventory_bp.route("/add", methods=["GET", "POST"])
@login_required
def add_product():

    if request.method == "POST":

        try:
            name = request.form.get("name", "").strip()
            sku = request.form.get("sku", "").strip() or None
            barcode = request.form.get("barcode", "").strip() or None

            category_name = request.form.get(
                "category", ""
            ).strip()

            description = request.form.get(
                "description", ""
            ).strip()

            if not name:
                raise ValueError("Product name is required.")

            purchase_price = Decimal(
                request.form.get("purchase_price", "0")
            )

            selling_price = Decimal(
                request.form.get("selling_price", "0")
            )

            quantity = int(
                request.form.get("quantity", "0")
            )

            reorder_level = int(
                request.form.get("reorder_level", "5")
            )

            gst_rate = Decimal(
                request.form.get("gst_rate", "0")
            )

            if (
                purchase_price < 0
                or selling_price < 0
                or quantity < 0
                or reorder_level < 0
                or gst_rate < 0
                or gst_rate > 100
            ):
                raise ValueError(
                    "Invalid price, stock or GST value."
                )

            if purchase_price.as_tuple().exponent < -2:
                raise ValueError(
                    "Purchase price supports only 2 decimal places."
                )

            if selling_price.as_tuple().exponent < -2:
                raise ValueError(
                    "Selling price supports only 2 decimal places."
                )

            if sku and Product.query.filter_by(sku=sku).first():
                raise ValueError("SKU already exists.")

            if barcode and Product.query.filter_by(barcode=barcode).first():
                raise ValueError("Barcode already exists.")

            category = None

            if category_name:

                category = Category.query.filter_by(
                    name=category_name
                ).first()

                if not category:
                    category = Category(name=category_name)
                    db.session.add(category)
                    db.session.flush()

            product = Product(
                name=name,
                sku=sku,
                barcode=barcode,
                category=category,
                description=description,
                purchase_price=purchase_price,
                selling_price=selling_price,
                quantity=quantity,
                reorder_level=reorder_level,
                gst_rate=gst_rate
            )

            db.session.add(product)
            db.session.flush()

            if quantity > 0:

                db.session.add(
                    StockMovement(
                        product_id=product.id,
                        movement_type="IN",
                        quantity=quantity,
                        reference="INITIAL STOCK",
                        note="Initial product stock"
                    )
                )

            db.session.commit()

            flash("Product added successfully!", "success")

            return redirect(url_for("inventory.index"))

        except (ValueError, InvalidOperation) as e:
            db.session.rollback()
            flash(str(e), "danger")

        except Exception:
            db.session.rollback()
            flash(
                "Unable to add product. Check SKU, barcode and form values.",
                "danger"
            )

    return render_template("inventory/add_product.html")


# ==========================================
# EDIT PRODUCT
# ==========================================

@inventory_bp.route("/edit/<int:product_id>", methods=["GET", "POST"])
@login_required
def edit_product(product_id):

    product = Product.query.get_or_404(product_id)

    if request.method == "POST":

        try:
            name = request.form.get("name", "").strip()
            sku = request.form.get("sku", "").strip() or None
            barcode = request.form.get("barcode", "").strip() or None

            category_name = request.form.get(
                "category", ""
            ).strip()

            if not name:
                raise ValueError("Product name is required.")

            purchase_price = Decimal(
                request.form.get("purchase_price", "0")
            )

            selling_price = Decimal(
                request.form.get("selling_price", "0")
            )

            quantity = int(
                request.form.get("quantity", "0")
            )

            reorder_level = int(
                request.form.get("reorder_level", "5")
            )

            gst_rate = Decimal(
                request.form.get("gst_rate", "0")
            )

            if (
                purchase_price < 0
                or selling_price < 0
                or quantity < 0
                or reorder_level < 0
                or gst_rate < 0
                or gst_rate > 100
            ):
                raise ValueError(
                    "Invalid price, stock or GST value."
                )

            if (
                purchase_price.as_tuple().exponent < -2
                or selling_price.as_tuple().exponent < -2
            ):
                raise ValueError(
                    "Prices support only 2 decimal places."
                )

            duplicate_sku = Product.query.filter(
                Product.sku == sku,
                Product.id != product.id
            ).first() if sku else None

            duplicate_barcode = Product.query.filter(
                Product.barcode == barcode,
                Product.id != product.id
            ).first() if barcode else None

            if duplicate_sku or duplicate_barcode:
                raise ValueError(
                    "SKU or barcode already belongs to another product."
                )

            category = None

            if category_name:

                category = Category.query.filter_by(
                    name=category_name
                ).first()

                if not category:
                    category = Category(name=category_name)
                    db.session.add(category)
                    db.session.flush()

            old_quantity = product.quantity

            product.name = name
            product.sku = sku
            product.barcode = barcode
            product.category = category

            product.description = request.form.get(
                "description", ""
            ).strip()

            product.purchase_price = purchase_price
            product.selling_price = selling_price
            product.quantity = quantity
            product.reorder_level = reorder_level
            product.gst_rate = gst_rate

            difference = quantity - old_quantity

            if difference != 0:

                db.session.add(
                    StockMovement(
                        product_id=product.id,
                        movement_type="IN" if difference > 0 else "OUT",
                        quantity=abs(difference),
                        reference="STOCK ADJUSTMENT",
                        note="Manual stock adjustment"
                    )
                )

            db.session.commit()

            flash("Product updated successfully!", "success")

            return redirect(url_for("inventory.index"))

        except (ValueError, InvalidOperation) as e:
            db.session.rollback()
            flash(str(e), "danger")

        except Exception:
            db.session.rollback()
            flash("Unable to update product.", "danger")

    return render_template(
        "inventory/edit_product.html",
        product=product
    )


# ==========================================
# DELETE PRODUCT (SOFT DELETE)
# ==========================================

@inventory_bp.route("/delete/<int:product_id>", methods=["POST"])
@login_required
def delete_product(product_id):

    product = Product.query.get_or_404(product_id)

    product.is_active = False

    db.session.commit()

    flash(
        "Product removed from active inventory.",
        "success"
    )

    return redirect(url_for("inventory.index"))


# ==========================================
# CATEGORY MANAGEMENT
# ==========================================

# DISPLAY ALL CATEGORIES

@inventory_bp.route("/categories")
@login_required
def categories():

    categories = Category.query.order_by(
        Category.id.desc()
    ).all()

    return render_template(
        "inventory/categories.html",
        categories=categories,
        edit_category=None
    )


# ADD CATEGORY

@inventory_bp.route("/categories/add", methods=["POST"])
@login_required
def add_category():

    try:
        name = request.form.get("name", "").strip()

        description = request.form.get(
            "description", ""
        ).strip()

        if not name:
            raise ValueError("Category name is required.")

        existing = Category.query.filter(
            db.func.lower(Category.name) == name.lower()
        ).first()

        if existing:
            raise ValueError("This category already exists.")

        category = Category(
            name=name,
            description=description
        )

        db.session.add(category)
        db.session.commit()

        flash("Category added successfully!", "success")

    except ValueError as e:
        db.session.rollback()
        flash(str(e), "danger")

    except Exception:
        db.session.rollback()
        flash("Unable to add category.", "danger")

    return redirect(url_for("inventory.categories"))


# EDIT / UPDATE CATEGORY

@inventory_bp.route(
    "/categories/edit/<int:category_id>",
    methods=["GET", "POST"]
)
@login_required
def edit_category(category_id):

    category = Category.query.get_or_404(category_id)

    if request.method == "POST":

        try:
            name = request.form.get("name", "").strip()

            description = request.form.get(
                "description", ""
            ).strip()

            if not name:
                raise ValueError("Category name is required.")

            existing = Category.query.filter(
                db.func.lower(Category.name) == name.lower(),
                Category.id != category.id
            ).first()

            if existing:
                raise ValueError("This category already exists.")

            category.name = name
            category.description = description

            db.session.commit()

            flash("Category updated successfully!", "success")

            return redirect(url_for("inventory.categories"))

        except ValueError as e:
            db.session.rollback()
            flash(str(e), "danger")

        except Exception:
            db.session.rollback()
            flash("Unable to update category.", "danger")

    categories = Category.query.order_by(
        Category.id.desc()
    ).all()

    return render_template(
        "inventory/categories.html",
        categories=categories,
        edit_category=category
    )


# DELETE CATEGORY

@inventory_bp.route(
    "/categories/delete/<int:category_id>",
    methods=["POST"]
)
@login_required
def delete_category(category_id):

    category = Category.query.get_or_404(category_id)

    if category.products:

        flash(
            "Cannot delete category because products are linked to it.",
            "danger"
        )

        return redirect(url_for("inventory.categories"))

    try:
        db.session.delete(category)
        db.session.commit()

        flash("Category deleted successfully!", "success")

    except Exception:
        db.session.rollback()
        flash("Unable to delete category.", "danger")

    return redirect(url_for("inventory.categories"))
