UPSELLER_COLUMNS = {
    "platform_order_number": "Nº de Pedido da Plataforma",
    "upseller_order_number": "Nº de Pedido",
    "platform": "Plataformas",
    "store_name": "Nome da Loja no UpSeller",
    "product_name": "Nome do Anúncio",
    "listing_id": "ID do Anúncio",
    "sku": "SKU",
    "variation": "Variação",
    "variant_id": "ID da Variante",
    "product_image_url": "Link da Imagem",
    "product_price": "Preço de Produto",
    "product_quantity": "Qtd. do Produto",
}

REQUIRED_UPSELLER_COLUMNS = (
    UPSELLER_COLUMNS["platform_order_number"],
    UPSELLER_COLUMNS["product_name"],
    UPSELLER_COLUMNS["listing_id"],
    UPSELLER_COLUMNS["sku"],
    UPSELLER_COLUMNS["variation"],
    UPSELLER_COLUMNS["product_quantity"],
)


# Optional columns: read when the export has them, never required. The current UpSeller export
# (12 columns + fiscal ones) has neither of them; these are the names such an export may use.
OPTIONAL_UPSELLER_COLUMNS = {
    "customer_name": ("Nome do Comprador", "Comprador", "Nome do Cliente", "Cliente",
                      "Nome do Destinatário", "Destinatário", "Nome do Recebedor", "Nome Completo"),
    "order_date": ("Data do Pedido", "Data de Criação do Pedido", "Data de Criação",
                   "Data de Pagamento", "Data"),
}
