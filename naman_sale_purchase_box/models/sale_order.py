# -*- coding: utf-8 -*-
from datetime import date, datetime, time

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    x_year_history_count = fields.Integer(
        string='Year History',
        compute='_compute_year_history_count',
    )

    def _get_year_history_bounds(self):
        """Return (year, start_date, end_date, start_dt_utc, end_dt_utc) for current calendar year."""
        today = fields.Date.context_today(self)
        year = today.year
        start_date = date(year, 1, 1)
        end_date = date(year, 12, 31)

        tz_name = self.env.user.tz or self.env.context.get('tz') or 'UTC'
        try:
            user_tz = pytz.timezone(tz_name)
        except Exception:
            user_tz = pytz.UTC

        start_local = user_tz.localize(datetime.combine(start_date, time.min))
        end_local = user_tz.localize(datetime.combine(end_date, time.max))
        start_dt_utc = start_local.astimezone(pytz.UTC).replace(tzinfo=None)
        end_dt_utc = end_local.astimezone(pytz.UTC).replace(tzinfo=None)
        return year, start_date, end_date, start_dt_utc, end_dt_utc

    def _get_year_so_domain(self, partner, company, start_dt_utc, end_dt_utc, exclude_order_id=False):
        """Build domain for confirmed sales orders of a commercial partner in the calendar year."""
        domain = [
            ('partner_id.commercial_partner_id', '=', partner.id),
            ('state', '=', 'sale'),
            ('date_order', '>=', start_dt_utc),
            ('date_order', '<=', end_dt_utc),
        ]
        if company:
            domain.append(('company_id', '=', company.id))
        if exclude_order_id:
            domain.append(('id', '!=', exclude_order_id))
        return domain

    def _get_year_invoice_domain(self, partner, company, start_date, end_date, exclude_inv_ids=None):
        """Build domain for posted customer invoices of a commercial partner in the calendar year."""
        domain = [
            ('commercial_partner_id', '=', partner.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            '|',
            '&', ('invoice_date', '>=', start_date), ('invoice_date', '<=', end_date),
            '&', ('invoice_date', '=', False),
            '&', ('date', '>=', start_date), ('date', '<=', end_date),
        ]
        if company:
            domain.append(('company_id', '=', company.id))
        if exclude_inv_ids:
            domain.append(('id', 'not in', list(exclude_inv_ids)))
        return domain

    @api.depends('partner_id', 'company_id')
    def _compute_year_history_count(self):
        """Count previous confirmed sales orders and posted invoices for the customer this calendar year."""
        _, start_date, end_date, start_dt_utc, end_dt_utc = self._get_year_history_bounds()
        SaleOrder = self.env['sale.order'].sudo()
        AccountMove = self.env['account.move'].sudo()

        for order in self:
            partner = order.partner_id.commercial_partner_id
            if not partner:
                order.x_year_history_count = 0
                continue

            origin = order._origin
            has_real_id = bool(origin and isinstance(origin.id, int))
            exclude_order_id = origin.id if has_real_id else False
            exclude_inv_ids = origin.invoice_ids.ids if has_real_id else []
            company = order.company_id or self.env.company

            so_count = SaleOrder.search_count(
                self._get_year_so_domain(partner, company, start_dt_utc, end_dt_utc, exclude_order_id)
            )
            inv_count = AccountMove.search_count(
                self._get_year_invoice_domain(partner, company, start_date, end_date, exclude_inv_ids)
            )
            order.x_year_history_count = so_count + inv_count

    def action_view_year_history(self):
        """Open a dialog listing all previous orders and invoices for this customer in the current year."""
        self.ensure_one()
        if not self.partner_id:
            raise UserError(_("Please select a Customer first."))

        wizard = self.env['naman.sale.year.history.wizard'].create_from_sale_order(self)
        return {
            'name': _(
                "Previous Orders & Invoices (%s) — %s",
                wizard.year_label,
                self.partner_id.commercial_partner_id.display_name,
            ),
            'type': 'ir.actions.act_window',
            'res_model': 'naman.sale.year.history.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }
