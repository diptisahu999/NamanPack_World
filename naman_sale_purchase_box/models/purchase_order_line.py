# -*- coding: utf-8 -*-
from odoo import fields, models


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    x_qtty_box = fields.Float(
        string='Box',
        related='product_id.x_qtty_box',
        store=True,
        readonly=True,
    )
