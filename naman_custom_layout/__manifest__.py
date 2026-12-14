{
    'name': 'Naman Custom Layout',
    'version': '1.0',
    'category': 'Website',
    'summary': 'Custom favicon and topbar icon configuration',
    'depends': ['web', 'auth_signup', 'auth_passkey'],
    'data': [
        'views/web_layout_templates.xml',
        'views/res_partner_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'naman_custom_layout/static/src/css/rupee_icon.css',
            'naman_custom_layout/static/src/css/hide_support_systray.css',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
