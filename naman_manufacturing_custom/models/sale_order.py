# -*- coding: utf-8 -*-
from odoo import models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        res = super().action_confirm()
        self._create_manufacturing_orders_on_confirm()
        return res

    def _create_manufacturing_orders_on_confirm(self):
        """Create and confirm a Manufacturing Order for every storable product line on SO confirmation."""
        MrpProduction = self.env['mrp.production'].sudo()
        MrpBom = self.env['mrp.bom'].sudo()

        for order in self:
            if order.state != 'sale':
                continue

            existing_line_ids = set(order.mrp_production_ids.mapped('sale_line_id').ids)
            for line in order.order_line:
                if line.display_type or not line.product_id or line.product_uom_qty <= 0:
                    continue
                if line.id in existing_line_ids:
                    continue
                if line.product_id.type == 'service' or not line.product_id.is_storable:
                    continue

                bom = MrpBom._bom_find(
                    line.product_id,
                    company_id=order.company_id.id,
                    bom_type='normal',
                ).get(line.product_id)

                vals = {
                    'product_id': line.product_id.id,
                    'product_qty': line.product_uom_qty,
                    'product_uom_id': line.product_uom_id.id,
                    'bom_id': bom.id if bom else False,
                    'origin': order.name,
                    'company_id': order.company_id.id,
                    'sale_line_id': line.id,
                }
                if order.stock_reference_ids:
                    vals['reference_ids'] = [(6, 0, order.stock_reference_ids.ids)]

                mo = MrpProduction.create(vals)
                mo.action_confirm()
