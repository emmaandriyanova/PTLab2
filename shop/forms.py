from django import forms


class PurchaseForm(forms.Form):
    person = forms.CharField(label="Имя покупателя", max_length=200, strip=True)
    address = forms.CharField(label="Адрес доставки", max_length=200, strip=True)
