# -*- coding: utf-8 -*-
from datetime import date, datetime

from odoo import _, fields, models


def _open_document_action(record):
    """Return a window action to open a sale.order or account.move record."""
    if not record:
        return {'type': 'ir.actions.act_window_close'}
    return {
        'type': 'ir.actions.act_window',
        'res_model': record._name,
        'res_id': record.id,
        'view_mode': 'form',
        'target': 'current',
    }


class NamanSaleYearHistoryWizard(models.TransientModel):
    _name = 'naman.sale.year.history.wizard'
    _description = 'Sales Order & Rate History for Current Calendar Year'

    mode = fields.Selection(
        [('product', 'Product Rate History'), ('customer', 'Customer Year Orders')],
        string='Mode',
        required=True,
        default='customer',
        readonly=True,
    )
    order_id = fields.Many2one('sale.order', string='Current Order', readonly=True)
    order_line_id = fields.Many2one('sale.order.line', string='Current Order Line', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer', readonly=True)
    product_id = fields.Many2one('product.product', string='Product', readonly=True)
    target_uom_id = fields.Many2one('uom.uom', string='Current UoM', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    year_label = fields.Char(string='Calendar Year', readonly=True)
    can_apply_rate = fields.Boolean(string='Can Apply Rate', readonly=True)

    total_orders_count = fields.Integer(string='Sales Orders', readonly=True)
    total_invoices_count = fields.Integer(string='Invoices', readonly=True)
    total_lines_count = fields.Integer(string='Total Lines', readonly=True)

    doc_line_ids = fields.One2many(
        'naman.sale.year.history.doc',
        'wizard_id',
        string='Orders & Invoices',
        readonly=True,
    )
    item_line_ids = fields.One2many(
        'naman.sale.year.history.line',
        'wizard_id',
        string='Item Rate History',
        readonly=True,
    )

    @staticmethod
    def _summarize_products(product_names):
        """Return a concise comma-separated summary of up to 3 product names."""
        unique = list(dict.fromkeys(product_names))
        if len(unique) <= 3:
            return ', '.join(unique)
        return f"{', '.join(unique[:3])} (+{len(unique) - 3} more)"

    @staticmethod
    def _build_so_item_entry(sol, doc_date, net_rate):
        """Build a normalized item-history entry tuple for sorting and creation."""
        return (
            (doc_date or date.min, sol.create_date or datetime.min, sol.id),
            {
                'doc_date': doc_date,
                'doc_type': 'so',
                'doc_name': sol.order_id.name,
                'product_id': sol.product_id.id,
                'x_qtty_box': sol.x_qtty_box,
                'quantity': sol.product_uom_qty,
                'uom_id': sol.product_uom_id.id,
                'currency_id': (sol.currency_id or sol.order_id.currency_id).id,
                'price_unit': sol.price_unit,
                'discount': sol.discount,
                'net_rate': net_rate,
                'price_subtotal': sol.price_subtotal,
                'sale_order_id': sol.order_id.id,
            },
        )

    @staticmethod
    def _build_inv_item_entry(aml, doc_date, net_rate):
        """Build a normalized item-history entry tuple for an invoice line."""
        box_qty = (
            aml.sale_line_ids.x_qtty_box
            if len(aml.sale_line_ids) == 1 and aml.sale_line_ids.product_uom_qty == aml.quantity
            else 0.0
        )
        return (
            (doc_date or date.min, aml.create_date or datetime.min, aml.id),
            {
                'doc_date': doc_date,
                'doc_type': 'inv',
                'doc_name': aml.move_id.name,
                'product_id': aml.product_id.id,
                'x_qtty_box': box_qty,
                'quantity': aml.quantity,
                'uom_id': aml.product_uom_id.id,
                'currency_id': (aml.currency_id or aml.move_id.currency_id).id,
                'price_unit': aml.price_unit,
                'discount': aml.discount,
                'net_rate': net_rate,
                'price_subtotal': aml.price_subtotal,
                'move_id': aml.move_id.id,
            },
        )

    def create_from_sale_order(self, order):
        """Create and populate a customer-level year history wizard from a sale.order."""
        partner = order.partner_id.commercial_partner_id
        company = order.company_id or self.env.company
        year, start_date, end_date, start_dt_utc, end_dt_utc = order._get_year_history_bounds()

        origin = order._origin
        has_real_id = bool(origin and isinstance(origin.id, int))
        exclude_order_id = origin.id if has_real_id else False
        exclude_inv_ids = origin.invoice_ids.ids if has_real_id else []

        orders = self.env['sale.order'].sudo().search(
            order._get_year_so_domain(partner, company, start_dt_utc, end_dt_utc, exclude_order_id),
            order='date_order desc, id desc',
        )
        invoices = self.env['account.move'].sudo().search(
            order._get_year_invoice_domain(partner, company, start_date, end_date, exclude_inv_ids),
            order='invoice_date desc, date desc, id desc',
        )

        doc_entries = []
        item_entries = []

        for so in orders:
            doc_date = fields.Datetime.context_timestamp(self, so.date_order).date() if so.date_order else False
            product_lines = so.order_line.filtered(lambda l: not l.display_type and l.product_id)
            doc_entries.append((
                (doc_date or start_date, so.create_date or datetime.min, so.id),
                {
                    'doc_date': doc_date,
                    'doc_type': 'so',
                    'doc_name': so.name,
                    'partner_id': so.partner_id.id,
                    'product_summary': self._summarize_products(product_lines.mapped('product_id.display_name')),
                    'currency_id': so.currency_id.id,
                    'amount_untaxed': so.amount_untaxed,
                    'amount_total': so.amount_total,
                    'sale_order_id': so.id,
                },
            ))
            for sol in product_lines:
                net_rate = sol.price_unit * (1.0 - (sol.discount or 0.0) / 100.0)
                item_entries.append(self._build_so_item_entry(sol, doc_date, net_rate))

        for inv in invoices:
            doc_date = inv.invoice_date or inv.date
            product_lines = inv.invoice_line_ids.filtered(lambda l: l.display_type == 'product' and l.product_id)
            doc_entries.append((
                (doc_date or start_date, inv.create_date or datetime.min, inv.id),
                {
                    'doc_date': doc_date,
                    'doc_type': 'inv',
                    'doc_name': inv.name,
                    'partner_id': inv.partner_id.id,
                    'product_summary': self._summarize_products(product_lines.mapped('product_id.display_name')),
                    'currency_id': inv.currency_id.id,
                    'amount_untaxed': inv.amount_untaxed,
                    'amount_total': inv.amount_total,
                    'move_id': inv.id,
                },
            ))
            for aml in product_lines:
                net_rate = aml.price_unit * (1.0 - (aml.discount or 0.0) / 100.0)
                item_entries.append(self._build_inv_item_entry(aml, doc_date, net_rate))

        doc_entries.sort(key=lambda item: item[0], reverse=True)
        item_entries.sort(key=lambda item: item[0], reverse=True)

        return self.create({
            'mode': 'customer',
            'order_id': origin.id if has_real_id else False,
            'partner_id': partner.id,
            'currency_id': order.currency_id.id,
            'year_label': f"{year} (Jan 1 – Dec 31)",
            'total_orders_count': len(orders),
            'total_invoices_count': len(invoices),
            'total_lines_count': len(item_entries),
            'doc_line_ids': [(0, 0, vals) for _, vals in doc_entries],
            'item_line_ids': [(0, 0, vals) for _, vals in item_entries],
        })

    def create_from_order_line(self, line):
        """Create and populate a product-level rate history wizard from a sale.order.line."""
        order = line.order_id
        partner = order.partner_id.commercial_partner_id
        product = line.product_id
        company = line.company_id or order.company_id or self.env.company
        target_uom = line.product_uom_id or product.uom_id
        target_currency = line.currency_id or order.currency_id or company.currency_id

        year, start_date, end_date, start_dt_utc, end_dt_utc = order._get_year_history_bounds()

        origin_order = order._origin
        origin_line = line._origin
        has_real_order = bool(origin_order and isinstance(origin_order.id, int))
        has_real_line = bool(origin_line and isinstance(origin_line.id, int))

        exclude_order_id = origin_order.id if has_real_order else False
        exclude_line_id = origin_line.id if has_real_line else False
        exclude_inv_line_ids = origin_line.invoice_lines.ids if has_real_line else []

        so_line_domain = [
            ('order_id.partner_id.commercial_partner_id', '=', partner.id),
            ('product_id', '=', product.id),
            ('state', '=', 'sale'),
            ('display_type', '=', False),
            ('order_id.date_order', '>=', start_dt_utc),
            ('order_id.date_order', '<=', end_dt_utc),
        ]
        if company:
            so_line_domain.append(('company_id', '=', company.id))
        if exclude_order_id:
            so_line_domain.append(('order_id', '!=', exclude_order_id))
        if exclude_line_id:
            so_line_domain.append(('id', '!=', exclude_line_id))

        inv_line_domain = [
            ('move_id.commercial_partner_id', '=', partner.id),
            ('product_id', '=', product.id),
            ('move_id.move_type', '=', 'out_invoice'),
            ('move_id.state', '=', 'posted'),
            ('display_type', '=', 'product'),
            '|',
            '&', ('move_id.invoice_date', '>=', start_date), ('move_id.invoice_date', '<=', end_date),
            '&', ('move_id.invoice_date', '=', False),
            '&', ('move_id.date', '>=', start_date), ('move_id.date', '<=', end_date),
        ]
        if company:
            inv_line_domain.append(('company_id', '=', company.id))
        if exclude_inv_line_ids:
            inv_line_domain.append(('id', 'not in', exclude_inv_line_ids))

        so_lines = self.env['sale.order.line'].sudo().search(so_line_domain, order='id desc')
        inv_lines = self.env['account.move.line'].sudo().search(inv_line_domain, order='id desc')

        item_entries = []
        seen_orders = set()
        seen_invoices = set()

        for sol in so_lines:
            seen_orders.add(sol.order_id.id)
            doc_date = fields.Datetime.context_timestamp(self, sol.order_id.date_order).date() if sol.order_id.date_order else False
            raw_net = sol.price_unit * (1.0 - (sol.discount or 0.0) / 100.0)
            converted_rate = line._convert_earlier_rate(
                raw_net,
                src_uom=sol.product_uom_id,
                dst_uom=target_uom,
                src_currency=sol.currency_id,
                dst_currency=target_currency,
                company=company,
                conv_date=doc_date or fields.Date.context_today(self),
            )
            item_entries.append(self._build_so_item_entry(sol, doc_date, converted_rate))

        for aml in inv_lines:
            seen_invoices.add(aml.move_id.id)
            doc_date = aml.invoice_date or aml.date
            raw_net = aml.price_unit * (1.0 - (aml.discount or 0.0) / 100.0)
            converted_rate = line._convert_earlier_rate(
                raw_net,
                src_uom=aml.product_uom_id,
                dst_uom=target_uom,
                src_currency=aml.currency_id,
                dst_currency=target_currency,
                company=company,
                conv_date=doc_date or fields.Date.context_today(self),
            )
            item_entries.append(self._build_inv_item_entry(aml, doc_date, converted_rate))

        item_entries.sort(key=lambda item: item[0], reverse=True)

        return self.create({
            'mode': 'product',
            'order_id': origin_order.id if has_real_order else False,
            'order_line_id': origin_line.id if has_real_line else False,
            'partner_id': partner.id,
            'product_id': product.id,
            'target_uom_id': target_uom.id if target_uom else False,
            'currency_id': target_currency.id if target_currency else False,
            'year_label': f"{year} (Jan 1 – Dec 31)",
            'can_apply_rate': bool(has_real_line and origin_order.state in ('draft', 'sent')),
            'total_orders_count': len(seen_orders),
            'total_invoices_count': len(seen_invoices),
            'total_lines_count': len(item_entries),
            'item_line_ids': [(0, 0, vals) for _, vals in item_entries],
        })


class NamanSaleYearHistoryDoc(models.TransientModel):
    _name = 'naman.sale.year.history.doc'
    _description = 'Sales Order & Invoice Summary Row for Year History'

    wizard_id = fields.Many2one('naman.sale.year.history.wizard', required=True, ondelete='cascade')
    doc_date = fields.Date(string='Date')
    doc_type = fields.Selection([('so', 'Sales Order'), ('inv', 'Invoice')], string='Type')
    doc_name = fields.Char(string='Reference')
    partner_id = fields.Many2one('res.partner', string='Order Partner')
    product_summary = fields.Char(string='Products')
    currency_id = fields.Many2one('res.currency', string='Currency')
    amount_untaxed = fields.Monetary(string='Untaxed', currency_field='currency_id')
    amount_total = fields.Monetary(string='Total', currency_field='currency_id')
    sale_order_id = fields.Many2one('sale.order', string='Sales Order')
    move_id = fields.Many2one('account.move', string='Invoice')

    def action_open_document(self):
        """Open the underlying Sales Order or Customer Invoice."""
        self.ensure_one()
        return _open_document_action(self.sale_order_id or self.move_id)


class NamanSaleYearHistoryLine(models.TransientModel):
    _name = 'naman.sale.year.history.line'
    _description = 'Sales Order & Invoice Line Row for Year History'

    wizard_id = fields.Many2one('naman.sale.year.history.wizard', required=True, ondelete='cascade')
    doc_date = fields.Date(string='Date')
    doc_type = fields.Selection([('so', 'Sales Order'), ('inv', 'Invoice')], string='Type')
    doc_name = fields.Char(string='Reference')
    product_id = fields.Many2one('product.product', string='Product')
    x_qtty_box = fields.Float(string='Box')
    quantity = fields.Float(string='Qty')
    uom_id = fields.Many2one('uom.uom', string='UoM')
    currency_id = fields.Many2one('res.currency', string='Currency')
    price_unit = fields.Float(string='Unit Price', digits='Product Price')
    discount = fields.Float(string='Disc.%')
    net_rate = fields.Float(string='Net Rate', digits='Product Price')
    price_subtotal = fields.Monetary(string='Subtotal', currency_field='currency_id')
    sale_order_id = fields.Many2one('sale.order', string='Sales Order')
    move_id = fields.Many2one('account.move', string='Invoice')

    def action_open_document(self):
        """Open the underlying Sales Order or Customer Invoice."""
        self.ensure_one()
        return _open_document_action(self.sale_order_id or self.move_id)

    def action_apply_rate(self):
        """Apply this historical net rate to the originating quotation/order line."""
        self.ensure_one()
        line = self.wizard_id.order_line_id
        if line and line.order_id.state in ('draft', 'sent'):
            line.price_unit = self.net_rate
        return {'type': 'ir.actions.act_window_close'}
