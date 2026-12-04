"""Odoo View DSL — generator for the unified view DSL (element → view → view type binding → composition).

Lowers the IR from the specification docs/dsl_qweb_owl_specification.md into:
  Backend A: standard views → ir.ui.view / ir.actions.act_window (Odoo data XML)
  Backend B: custom views → OWL component triple (.js/.xml/.scss) + registration
"""

__version__ = "0.1.0"
