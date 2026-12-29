# -*- coding: utf-8 -*-
{
    'name': 'Naman Sale & Purchase Box Column',
    'version': '19.0.1.0.0',
    'category': 'Sales/Purchase',
    'summary': 'Fetch Nos per Box/Pack on Sale and Purchase order lines and PDF reports',
    'depends': ['sale', 'purchase', 'account', 'naman_manufacturing_custom'],
    'data': [
        'security/ir.model.access.csv',
        'views/sale_order_views.xml',
        'views/purchase_order_views.xml',
        'views/account_move_views.xml',
        'wizard/sale_year_history_wizard_views.xml',
        'report/sale_report_templates.xml',
        'report/purchase_report_templates.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
