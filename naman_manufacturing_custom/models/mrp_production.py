from odoo import _, models, fields, api
from odoo.exceptions import UserError
from odoo.tools import float_round


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    x_under_group = fields.Selection(related='product_id.x_under_group', readonly=True, store=True, string='Under Group')
    x_operator = fields.Char(string='Operator', help='Operator Name / Shift Lead')
    x_machine = fields.Char(string='Machine / Line', help='Machine Number / Workcenter, e.g. Machine 1, Machine 2, Machine 3, Machine 5')
    x_brand = fields.Char(string='Brand', compute='_compute_custom_weights', store=True, readonly=False)
    x_matl_core = fields.Char(string='Material + Core Details', compute='_compute_custom_weights', store=True, readonly=False)
    x_micron = fields.Char(string='Micron / Specification', compute='_compute_custom_weights', store=True, readonly=False)
    x_matl_wt = fields.Float(string='Material Wt (Grams/Kgs)', compute='_compute_custom_weights', store=True, readonly=False)
    x_core_wt = fields.Float(string='Core Wt (Grams/Kgs)', compute='_compute_custom_weights', store=True, readonly=False)
    x_gr_wgt = fields.Float(string='Gross Wt (Grams/Kgs)', compute='_compute_custom_weights', store=True, readonly=False)
    x_qtty_box = fields.Float(string='Nos per Box/Pack', compute='_compute_custom_weights', store=True, readonly=False)

    x_total_net_wt = fields.Float(string='Total Net Material Wt', compute='_compute_total_production_weights', store=True, readonly=False, help="Total Net Material Weight (Qty * Material Wt)")
    x_total_core_wt = fields.Float(string='Total Core Wt', compute='_compute_total_production_weights', store=True, readonly=False, help="Total Core Weight (Qty * Core Wt)")
    x_total_gross_wt = fields.Float(string='Total Gross Wt', compute='_compute_total_production_weights', store=True, readonly=False, help="Total Gross Weight (Qty * Gross Wt)")
    x_scrap_loss_wt = fields.Float(string='Scrap / Wastage Wt (Kgs)', default=0.0, help="Actual scrap/trimming/wastage weight in Kgs during production run")

    x_max_producible_qty = fields.Float(
        string='Can Manufacture (Available Stock)',
        compute='_compute_max_producible_qty',
        help='Maximum quantity of finished product that can be manufactured from currently available BoM raw materials.',
    )
    # x_limiting_component_id = fields.Many2one(
    #     'product.product',
    #     string='Limiting Raw Material',
    #     compute='_compute_max_producible_qty',
    #     help='Raw material component with the lowest available stock ratio.',
    # )

    @api.depends(
        'bom_id', 'bom_id.product_qty', 'bom_id.product_uom_id',
        'bom_id.bom_line_ids.product_id', 'bom_id.bom_line_ids.product_qty', 'bom_id.bom_line_ids.product_uom_id',
        'product_id', 'product_qty', 'product_uom_id', 'location_src_id',
        'move_raw_ids', 'move_raw_ids.product_id', 'move_raw_ids.product_uom_qty',
        'move_raw_ids.quantity', 'move_raw_ids.state',
    )
    def _compute_max_producible_qty(self):
        for record in self:
            req_per_unit = {}
            target_uom = record.product_uom_id or record.product_id.uom_id

            if record.bom_id and record.bom_id.bom_line_ids and target_uom:
                bom_finished_qty = record.bom_id.product_uom_id._compute_quantity(
                    record.bom_id.product_qty or 1.0,
                    target_uom,
                ) or 1.0
                for bline in record.bom_id.bom_line_ids:
                    comp = bline.product_id
                    if not comp or comp.type == 'service' or not comp.is_storable or bline.product_qty <= 0:
                        continue
                    req_in_base = bline.product_uom_id._compute_quantity(bline.product_qty, comp.uom_id)
                    req_per_unit[comp] = req_per_unit.get(comp, 0.0) + (req_in_base / bom_finished_qty)
            elif record.move_raw_ids and record.product_qty > 0:
                for move in record.move_raw_ids:
                    comp = move.product_id
                    if move.state == 'cancel' or not comp or comp.type == 'service' or not comp.is_storable or move.product_uom_qty <= 0:
                        continue
                    req_in_base = move.product_uom._compute_quantity(move.product_uom_qty, comp.uom_id)
                    req_per_unit[comp] = req_per_unit.get(comp, 0.0) + (req_in_base / record.product_qty)

            if not req_per_unit:
                record.x_max_producible_qty = 0.0
                # record.x_limiting_component_id = False
                continue

            min_possible = None
            # limiting_comp = False
            for comp, per_unit in req_per_unit.items():
                if per_unit <= 0:
                    continue
                comp_ctx = comp.with_context(location=record.location_src_id.id) if record.location_src_id else comp
                free_qty = max(comp_ctx.free_qty, 0.0)
                reserved_on_mo = sum(
                    move.product_uom._compute_quantity(move.quantity, comp.uom_id)
                    for move in record.move_raw_ids
                    if move.product_id == comp and move.state not in ('done', 'cancel')
                )
                avail = free_qty + max(reserved_on_mo, 0.0)
                possible = avail / per_unit
                if min_possible is None or possible < min_possible:
                    min_possible = possible
                    # limiting_comp = comp

            if min_possible is None:
                record.x_max_producible_qty = 0.0
                # record.x_limiting_component_id = False
            else:
                rounding = target_uom.rounding if target_uom else 0.01
                record.x_max_producible_qty = float_round(
                    max(min_possible, 0.0),
                    precision_rounding=rounding,
                    rounding_method='DOWN',
                )
                # record.x_limiting_component_id = limiting_comp

    @api.depends('product_id')
    def _compute_custom_weights(self):
        for record in self:
            if record.product_id:
                record.x_brand = getattr(record.product_id, 'x_brand', '') or ''
                record.x_matl_core = record.product_id.x_matl_core or ''
                record.x_micron = record.product_id.x_micron or ''
                record.x_qtty_box = record.product_id.x_qtty_box or 0.0
                record.x_matl_wt = record.product_id.x_matl_wt or 0.0
                record.x_core_wt = record.product_id.x_core_wt or 0.0
                record.x_gr_wgt = record.product_id.x_gr_wgt or 0.0
            else:
                record.x_brand = ''
                record.x_matl_core = ''
                record.x_micron = ''
                record.x_qtty_box = 0.0
                record.x_matl_wt = 0.0
                record.x_core_wt = 0.0
                record.x_gr_wgt = 0.0

    @api.depends('product_qty', 'qty_producing', 'x_matl_wt', 'x_core_wt', 'x_gr_wgt')
    def _compute_total_production_weights(self):
        for record in self:
            qty = record.qty_producing if (record.qty_producing and record.qty_producing > 0) else (record.product_qty or 0.0)
            record.x_total_net_wt = qty * (record.x_matl_wt or 0.0)
            record.x_total_core_wt = qty * (record.x_core_wt or 0.0)
            record.x_total_gross_wt = qty * (record.x_gr_wgt or 0.0)

    def action_manufacture_available_qty(self):
        """Split MO into available producible qty now + backorder for remaining qty."""
        self.ensure_one()
        avail_qty = self.x_max_producible_qty
        if avail_qty <= 0:
            raise UserError(_("No raw material quantity is available to manufacture right now."))
        if avail_qty >= self.product_qty:
            raise UserError(_("Full quantity (%.2f) is already available to manufacture.", self.product_qty))

        remaining_qty = self.product_qty - avail_qty
        self.do_unreserve()
        productions = self._split_productions({self: [avail_qty, remaining_qty]})
        now_mo = productions[0]
        backorder_mo = productions[1] if len(productions) > 1 else False
        now_mo.action_assign()

        msg = _(
            "Manufacturing Order split: %(now_qty).2f ready on %(now_mo)s; remaining %(rem_qty).2f moved to %(bo_mo)s for future.",
            now_qty=avail_qty,
            now_mo=now_mo.name,
            rem_qty=remaining_qty,
            bo_mo=backorder_mo.name if backorder_mo else _('Backorder'),
        )
        now_mo.message_post(body=msg)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('MO Split for Available Stock'),
                'message': msg,
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window',
                    'res_model': 'mrp.production',
                    'res_id': now_mo.id,
                    'view_mode': 'form',
                    'views': [[False, 'form']],
                    'target': 'current',
                },
            },
        }
