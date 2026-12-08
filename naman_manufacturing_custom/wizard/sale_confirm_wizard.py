# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class NamanSaleConfirmWizard(models.TransientModel):
    _name = 'naman.sale.confirm.wizard'
    _description = 'Sale Order Confirmation Fulfillment Wizard'

    order_id = fields.Many2one('sale.order', string='Sales Order', required=True)
    fulfillment_type = fields.Selection(
        [
            ('manufacturing', 'Manufacturing (Create Manufacturing Order)'),
            ('purchase', 'Purchase (Check Stock & Create RFQ if Needed)'),
        ],
        string='Fulfillment Option (Non-BoM Products)',
        default='purchase',
        required=True,
    )
    line_ids = fields.One2many('naman.sale.confirm.wizard.line', 'wizard_id', string='Product Availability')
    all_available = fields.Boolean(string='All Products Available', compute='_compute_all_available')
    has_bom_products = fields.Boolean(string='Has BoM Products', compute='_compute_bom_info')
    bom_product_names = fields.Char(string='Manufacturing Products (With BoM)', compute='_compute_bom_info')

    @api.depends('line_ids.shortage_qty')
    def _compute_all_available(self):
        for wizard in self:
            wizard.all_available = all(line.shortage_qty <= 0.0 for line in wizard.line_ids)

    @api.depends('order_id')
    def _compute_bom_info(self):
        MrpBom = self.env['mrp.bom'].sudo()
        for wizard in self:
            bom_names = []
            if wizard.order_id:
                for line in wizard.order_id.order_line:
                    if line.display_type or not line.product_id or line.product_uom_qty <= 0:
                        continue
                    if line.product_id.type == 'service' or not line.product_id.is_storable:
                        continue
                    bom = MrpBom._bom_find(
                        line.product_id,
                        company_id=wizard.order_id.company_id.id,
                        bom_type='normal',
                    ).get(line.product_id)
                    if bom and line.product_id.display_name not in bom_names:
                        bom_names.append(line.product_id.display_name)
            wizard.has_bom_products = bool(bom_names)
            wizard.bom_product_names = ', '.join(bom_names)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order_id = self.env.context.get('default_order_id') or res.get('order_id')
        if not order_id:
            return res
        order = self.env['sale.order'].browse(order_id)
        warehouse = order.warehouse_id
        MrpBom = self.env['mrp.bom'].sudo()

        # Aggregate ordered qty per non-BoM storable product in product's base UoM
        product_qty_map = {}
        for line in order.order_line:
            if line.display_type or not line.product_id or line.product_uom_qty <= 0:
                continue
            if line.product_id.type == 'service' or not line.product_id.is_storable:
                continue
            bom = MrpBom._bom_find(
                line.product_id,
                company_id=order.company_id.id,
                bom_type='normal',
            ).get(line.product_id)
            if bom:
                # Products with a BoM automatically go to Manufacturing
                continue
            qty_in_base = line.product_uom_id._compute_quantity(line.product_uom_qty, line.product_id.uom_id)
            product_qty_map[line.product_id] = product_qty_map.get(line.product_id, 0.0) + qty_in_base

        lines_vals = []
        for product, ordered_qty in product_qty_map.items():
            prod_ctx = product.with_context(warehouse_id=warehouse.id) if warehouse else product
            available_qty = max(prod_ctx.free_qty, 0.0)
            shortage_qty = max(ordered_qty - available_qty, 0.0)
            lines_vals.append((0, 0, {
                'product_id': product.id,
                'uom_id': product.uom_id.id,
                'ordered_qty': ordered_qty,
                'available_qty': available_qty,
                'shortage_qty': shortage_qty,
            }))
        res['line_ids'] = lines_vals
        return res

    def action_confirm_order(self):
        self.ensure_one()
        order = self.order_id

        if self.fulfillment_type == 'manufacturing':
            order.with_context(skip_fulfillment_wizard=True).action_confirm()
            order._create_manufacturing_orders_on_confirm(bom_only=False)
            return {'type': 'ir.actions.act_window_close'}

        # Purchase option for non-BoM products; BoM products still auto-create MOs
        shortage_lines = self.line_ids.filtered(lambda l: l.shortage_qty > 0.0)
        if not shortage_lines:
            order.with_context(skip_fulfillment_wizard=True).action_confirm()
            order._create_manufacturing_orders_on_confirm(bom_only=True)
            msg = _("All non-BoM products are available in stock. No Purchase RFQ is needed.")
            order.message_post(body=msg)
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Stock Available'),
                    'message': msg,
                    'type': 'success',
                    'sticky': False,
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

        # Confirm the Sales Order first, create MOs for BoM products, and create draft RFQs directly
        order.with_context(skip_fulfillment_wizard=True).action_confirm()
        order._create_manufacturing_orders_on_confirm(bom_only=True)

        PurchaseOrder = self.env['purchase.order'].sudo()
        now = fields.Datetime.now()
        lines_by_vendor = {}
        for line in shortage_lines:
            seller = line.product_id.seller_ids[:1]
            vendor = seller.partner_id if seller else False
            lines_by_vendor.setdefault(vendor, []).append(line)

        created_rfqs = self.env['purchase.order']
        for vendor, v_lines in lines_by_vendor.items():
            po_lines = []
            for line in v_lines:
                seller = line.product_id.seller_ids.filtered(lambda s: s.partner_id == vendor)[:1] if vendor else False
                price_unit = seller.price if seller else line.product_id.standard_price
                po_lines.append((0, 0, {
                    'product_id': line.product_id.id,
                    'name': line.product_id.display_name,
                    'product_qty': line.shortage_qty,
                    'product_uom_id': line.uom_id.id,
                    'price_unit': price_unit,
                    'date_planned': now,
                }))
            po_vals = {
                'partner_id': vendor.id if vendor else False,
                'origin': order.name,
                'company_id': order.company_id.id,
                'date_order': now,
                'date_planned': now,
                'order_line': po_lines,
            }
            if order.stock_reference_ids:
                po_vals['reference_ids'] = [(6, 0, order.stock_reference_ids.ids)]
            created_rfqs |= PurchaseOrder.create(po_vals)

        rfq_names = ', '.join(created_rfqs.mapped('name'))
        msg = _("Created Purchase RFQ(s) for unavailable products: %s", rfq_names)
        order.message_post(body=msg)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Purchase RFQ Created'),
                'message': msg,
                'type': 'info',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class NamanSaleConfirmWizardLine(models.TransientModel):
    _name = 'naman.sale.confirm.wizard.line'
    _description = 'Sale Order Confirmation Wizard Line'

    wizard_id = fields.Many2one('naman.sale.confirm.wizard', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product')
    uom_id = fields.Many2one('uom.uom', string='Unit')
    ordered_qty = fields.Float(string='Ordered Qty')
    available_qty = fields.Float(string='Available Qty')
    shortage_qty = fields.Float(string='To Purchase')
    availability_status = fields.Selection(
        [('available', 'Available'), ('shortage', 'Not Available')],
        string='Status',
        compute='_compute_availability_status',
    )

    @api.depends('shortage_qty')
    def _compute_availability_status(self):
        for line in self:
            line.availability_status = 'shortage' if line.shortage_qty > 0.0 else 'available'
