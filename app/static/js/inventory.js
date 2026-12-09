
document.addEventListener("DOMContentLoaded", function () {

    // Automatically remove success/error messages after 4 seconds
    const alerts = document.querySelectorAll(".alert");

    alerts.forEach(function (alert) {
        setTimeout(function () {
            alert.style.transition = "opacity 0.4s ease";
            alert.style.opacity = "0";

            setTimeout(function () {
                alert.remove();
            }, 400);
        }, 4000);
    });

    // Prevent accidental double submission
    const productForm = document.getElementById("productForm");

    if (productForm) {
        productForm.addEventListener("submit", function () {
            const submitButton = productForm.querySelector(
                'button[type="submit"]'
            );

            if (submitButton) {
                submitButton.disabled = true;
                submitButton.textContent = "Saving...";
            }
        });
    }

});
