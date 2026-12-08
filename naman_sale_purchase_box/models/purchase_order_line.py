# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    x_qtty_box = fields.Float(
        string='Box',
        default=0.0,
    )

    @api.onchange('x_qtty_box', 'product_id')
    def _onchange_x_qtty_box(self):
        for line in self:
            if line.x_qtty_box > 0 and line.product_id and line.product_id.x_qtty_box > 0:
                line.product_qty = line.x_qtty_box * line.product_id.x_qtty_box
