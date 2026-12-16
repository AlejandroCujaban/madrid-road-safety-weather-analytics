"""Selector compacto de distritos compartido por los dos filtros múltiples."""
from dash import Input, Output, State, ctx, dcc, html


# ==============================================================================
# PASO 1: Separar el resumen de las casillas editables
# QUÉ: Mantener la lista de valores en un checklist dentro de un desplegable.
# POR QUÉ: Abrir el menú no debe cambiar la altura de la fila de filtros.
# ==============================================================================
def district_picker(component_id, options, selected):
    labels = {opt['value']: opt['label'] for opt in options}
    if options and len(selected) == len(options):
        summary = 'Todos los distritos'
    elif len(selected) == 1:
        summary = labels[selected[0]]
    else:
        summary = f'{len(selected)} distritos seleccionados'
    return html.Details([
        html.Summary(summary, id=f'{component_id}-summary'),
        html.Div([
            html.Div([
                html.Button('Seleccionar todos', id=f'{component_id}-select-all', type='button',
                            className='district-select-all'),
                html.Button('Desmarcar todos', id=f'{component_id}-clear-all', type='button',
                            className='district-select-all'),
            ], className='district-picker-actions'),
            dcc.Checklist(id=component_id, options=options, value=selected),
        ], className='district-picker-menu'),
    ], className='district-picker')


# ==============================================================================
# PASO 2: Actualizar la selección y su resumen de forma independiente
# QUÉ: Conservar los valores de cada filtro y mostrar un texto breve en la caja.
# POR QUÉ: Los callbacks existentes reciben los mismos nombres o códigos.
# ==============================================================================
def register_district_selection(app):
    def update_selection(_select, _clear, options):
        if ctx.triggered_id.endswith('-clear-all'):
            return []
        return [option['value'] for option in options]

    for picker in ('districts', 'predict-day-districts'):
        app.callback(Output(picker, 'value'), Input(f'{picker}-select-all', 'n_clicks'),
                     Input(f'{picker}-clear-all', 'n_clicks'), State(picker, 'options'),
                     prevent_initial_call=True)(update_selection)
        app.clientside_callback("""
            function(selected, options) {
                const values = new Set(selected || []);
                const checked = (options || []).filter(option => values.has(option.value));
                if (!checked.length) return 'Selecciona distritos';
                if (checked.length === options.length) return 'Todos los distritos';
                if (checked.length === 1) return checked[0].label;
                return checked.length + ' distritos seleccionados';
            }
        """, Output(f'{picker}-summary', 'children'), Input(picker, 'value'), Input(picker, 'options'))
