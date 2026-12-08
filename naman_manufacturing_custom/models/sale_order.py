# -*- coding: utf-8 -*-
from odoo import _, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        if (
            not self.env.context.get('skip_fulfillment_wizard')
            and len(self) == 1
            and self.state in ('draft', 'sent')
            and self._has_storable_lines()
        ):
            if self._has_non_bom_storable_lines():
                return {
                    'name': _('Confirm Sales Order'),
                    'type': 'ir.actions.act_window',
                    'res_model': 'naman.sale.confirm.wizard',
                    'view_mode': 'form',
                    'target': 'new',
                    'context': {
                        'default_order_id': self.id,
                    },
                }
            # All storable products have a BoM -> automatically go to Manufacturing
            res = super().action_confirm()
            self._create_manufacturing_orders_on_confirm(bom_only=True)
            return res
        return super().action_confirm()

    def _has_storable_lines(self):
        return any(
            not line.display_type
            and line.product_id
            and line.product_uom_qty > 0
            and line.product_id.type != 'service'
            and line.product_id.is_storable
            for line in self.order_line
        )

    def _has_non_bom_storable_lines(self):
        MrpBom = self.env['mrp.bom'].sudo()
        for line in self.order_line:
            if line.display_type or not line.product_id or line.product_uom_qty <= 0:
                continue
            if line.product_id.type == 'service' or not line.product_id.is_storable:
                continue
            bom = MrpBom._bom_find(
                line.product_id,
                company_id=self.company_id.id,
                bom_type='normal',
            ).get(line.product_id)
            if not bom:
                return True
        return False

    def _create_manufacturing_orders_on_confirm(self, bom_only=False):
        """Create and confirm a Manufacturing Order for storable product lines on SO confirmation."""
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
                if bom_only and not bom:
                    continue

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
