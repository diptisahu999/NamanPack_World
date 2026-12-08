{
    'name': 'Naman Manufacturing Customizations',
    'version': '1.0',
    'category': 'Manufacturing',
    'summary': 'Add custom fields and automatic inventory UoM weight conversions matching NPW production sheets.',
    'depends': ['product', 'stock', 'mrp', 'sale_mrp', 'purchase'],
    'data': [
        'security/ir.model.access.csv',
        'views/product_views.xml',
        'views/mrp_production_views.xml',
        'views/mrp_bom_views.xml',
        'views/purchase_order_views.xml',
        'wizard/sale_confirm_wizard_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
