from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.decorators.http import require_safe

from .forms import PurchaseForm
from .models import Product
from .services import OutOfStock, purchase_one


@require_safe
def index(request):
    return render(request, "shop/index.html", {"products": Product.objects.order_by("pk")})


class PurchaseCreate(View):
    def get(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id)
        return render(request, "shop/purchase_form.html", {
            "product": product, "form": PurchaseForm(),
        })

    def post(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id)
        form = PurchaseForm(request.POST)
        status = 200
        if form.is_valid():
            try:
                purchase_one(product.pk, **form.cleaned_data)
            except OutOfStock as error:
                product.refresh_from_db()
                form.add_error(None, str(error))
                status = 409
            else:
                messages.success(request, f"Покупка оформлена: {product.name}.")
                return redirect("index")
        return render(request, "shop/purchase_form.html", {
            "product": product, "form": form,
        }, status=status)
