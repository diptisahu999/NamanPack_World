# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    x_qtty_box = fields.Float(
        string='Box',
        default=0.0,
    )
    x_earlier_rate = fields.Float(
        string='Earlier Rate',
        digits='Product Price',
        compute='_compute_earlier_order_rate',
    )
    x_earlier_rate_info = fields.Char(
        string='Earlier Ref',
        compute='_compute_earlier_order_rate',
    )

    @api.onchange('x_qtty_box', 'product_id')
    def _onchange_x_qtty_box(self):
        for line in self:
            if line.x_qtty_box > 0 and line.product_id and line.product_id.x_qtty_box > 0:
                line.product_uom_qty = line.x_qtty_box * line.product_id.x_qtty_box

    @api.depends('order_id.partner_id', 'product_id', 'order_id.company_id', 'product_uom_id', 'order_id.currency_id')
    def _compute_earlier_order_rate(self):
        """Populate each line with the latest rate charged to the same party."""
        cache = {}
        for line in self:
            partner = line.order_id.partner_id.commercial_partner_id
            if line.display_type or not line.product_id or not partner:
                line.x_earlier_rate = 0.0
                line.x_earlier_rate_info = False
                continue

            origin_line = line._origin
            origin_order = line.order_id._origin
            exclude_order_id = origin_order.id if origin_order else False
            exclude_line_id = origin_line.id if origin_line else False
            exclude_inv_ids = tuple(origin_line.invoice_lines.ids) if origin_line else ()

            company = line.company_id or line.order_id.company_id or self.env.company
            target_uom = line.product_uom_id or line.product_id.uom_id
            target_currency = line.currency_id or line.order_id.currency_id or company.currency_id

            cache_key = (
                partner.id,
                line.product_id.id,
                target_uom.id if target_uom else False,
                target_currency.id if target_currency else False,
                company.id if company else False,
                exclude_order_id,
                exclude_line_id,
                exclude_inv_ids,
            )
            if cache_key not in cache:
                cache[cache_key] = self._find_earlier_party_rate(
                    partner=partner,
                    product=line.product_id,
                    target_uom=target_uom,
                    target_currency=target_currency,
                    company=company,
                    exclude_order_id=exclude_order_id,
                    exclude_line_id=exclude_line_id,
                    exclude_inv_line_ids=list(exclude_inv_ids),
                )
            rate, info = cache[cache_key]
            line.x_earlier_rate = rate
            line.x_earlier_rate_info = info

    def _find_earlier_party_rate(
        self,
        partner,
        product,
        target_uom,
        target_currency,
        company,
        exclude_order_id=False,
        exclude_line_id=False,
        exclude_inv_line_ids=None,
    ):
        """Return (rate, ref_info) from the newest confirmed SO or posted invoice for party+product."""
        so_line = self._get_last_confirmed_so_line(
            partner, product, company, exclude_order_id, exclude_line_id
        )
        inv_line = self._get_last_posted_invoice_line(
            partner, product, company, exclude_inv_line_ids
        )

        chosen = None
        if so_line and inv_line:
            so_date = so_line.order_id.date_order.date() if so_line.order_id.date_order else False
            inv_date = inv_line.invoice_date or inv_line.date
            if inv_date and (not so_date or inv_date > so_date):
                chosen = ('inv', inv_line, inv_date)
            elif so_date and inv_date and so_date == inv_date:
                # Prefer whichever record was created later on the same date (excluding SO's own invoice)
                if so_line.create_date and inv_line.create_date and so_line.create_date > inv_line.create_date:
                    chosen = ('so', so_line, so_date)
                else:
                    chosen = ('inv', inv_line, inv_date)
            else:
                chosen = ('so', so_line, so_date)
        elif inv_line:
            chosen = ('inv', inv_line, inv_line.invoice_date or inv_line.date)
        elif so_line:
            so_date = so_line.order_id.date_order.date() if so_line.order_id.date_order else False
            chosen = ('so', so_line, so_date)

        if not chosen:
            return 0.0, False

        kind, rec, doc_date = chosen
        net_rate = rec.price_unit * (1.0 - (rec.discount or 0.0) / 100.0)
        rate = self._convert_earlier_rate(
            net_rate,
            src_uom=rec.product_uom_id,
            dst_uom=target_uom,
            src_currency=rec.currency_id,
            dst_currency=target_currency,
            company=company,
            conv_date=doc_date or fields.Date.context_today(self),
        )
        doc_name = rec.move_id.name if kind == 'inv' else rec.order_id.name
        info = f"{doc_name} ({doc_date})" if doc_date else doc_name
        return rate, info

    def _get_last_confirmed_so_line(self, partner, product, company, exclude_order_id, exclude_line_id):
        """Fetch the most recent confirmed sale.order.line for the given commercial partner and product."""
        domain = [
            ('order_id.partner_id.commercial_partner_id', '=', partner.id),
            ('product_id', '=', product.id),
            ('state', '=', 'sale'),
            ('display_type', '=', False),
        ]
        if company:
            domain.append(('company_id', '=', company.id))
        if exclude_order_id:
            domain.append(('order_id', '!=', exclude_order_id))
        if exclude_line_id:
            domain.append(('id', '!=', exclude_line_id))

        candidates = self.env['sale.order.line'].sudo().search(domain, order='id desc', limit=50)
        if not candidates:
            return self.env['sale.order.line']
        return max(candidates, key=lambda l: (l.order_id.date_order or l.create_date, l.id))

    def _get_last_posted_invoice_line(self, partner, product, company, exclude_inv_line_ids):
        """Fetch the most recent posted customer invoice line for the given commercial partner and product."""
        domain = [
            ('move_id.commercial_partner_id', '=', partner.id),
            ('product_id', '=', product.id),
            ('move_id.move_type', '=', 'out_invoice'),
            ('move_id.state', '=', 'posted'),
            ('display_type', '=', 'product'),
        ]
        if company:
            domain.append(('company_id', '=', company.id))
        if exclude_inv_line_ids:
            domain.append(('id', 'not in', exclude_inv_line_ids))

        return self.env['account.move.line'].sudo().search(
            domain, order='invoice_date desc, date desc, id desc', limit=1
        )

    def _convert_earlier_rate(self, rate, src_uom, dst_uom, src_currency, dst_currency, company, conv_date):
        """Convert rate into the target line's UoM and currency when needed."""
        if src_uom and dst_uom and src_uom != dst_uom and src_uom._has_common_reference(dst_uom):
            rate = src_uom._compute_price(rate, dst_uom)
        if src_currency and dst_currency and src_currency != dst_currency and company:
            rate = src_currency._convert(rate, dst_currency, company, conv_date)
        return rate

    def action_view_earlier_rate_history(self):
        """Open a popup listing all previous orders and invoices for this customer and product this year."""
        self.ensure_one()
        if not self.order_id.partner_id:
            raise UserError(_("Please select a Customer on the order first."))
        if not self.product_id:
            raise UserError(_("Please select a Product on the line first."))

        wizard = self.env['naman.sale.year.history.wizard'].create_from_order_line(self)
        return {
            'name': _(
                "Rate History (%s) — %s",
                wizard.year_label,
                self.product_id.display_name,
            ),
            'type': 'ir.actions.act_window',
            'res_model': 'naman.sale.year.history.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }
