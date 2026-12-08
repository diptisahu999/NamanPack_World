# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    partner_id = fields.Many2one(required=False)

    def button_confirm(self):
        for order in self:
            if not order.partner_id:
                raise UserError(_("Please select a Vendor before confirming the Purchase Order."))
        return super().button_confirm()
