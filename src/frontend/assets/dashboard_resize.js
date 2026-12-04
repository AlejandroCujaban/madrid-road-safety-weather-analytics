/* QUÉ: Sincronizar el tamaño de Plotly al cambiar contenedor o datos.
 * POR QUÉ: Actualizar figure puede conservar dimensiones calculadas en otra pestaña. */
(function () {
    const observed = new WeakSet();
    const bound = new WeakSet();
    const pending = new Set();
    const initialViews = new Map();
    let frame = null;
    function queue(container) {
        pending.add(container);
        if (frame === null) frame = requestAnimationFrame(flush);
    }
    // QUÉ: Mantener Madrid completo y fijo, conservando los tooltips.
    // POR QUÉ: El mapa compara distritos; no requiere navegación ni zoom manual.
    function fixedView(map, bounds, width, height, graphId) {
        ['scrollZoom', 'boxZoom', 'doubleClickZoom', 'touchZoomRotate',
         'dragPan', 'dragRotate', 'keyboard', 'touchPitch'].forEach(function (name) {
            if (map[name]) map[name].disable();
        });
        if (!bounds) return;
        const size = Math.round(width) + ':' + Math.round(height);
        const group = ['concentration', 'daily-map'].includes(graphId) ? 'district-maps' : graphId;
        let target = initialViews.get(group);
        if (!target || target.size !== size) {
            map.fitBounds(bounds, {padding: 20, duration: 0});
            target = {size: size, center: map.getCenter().toArray(), zoom: map.getZoom()};
            initialViews.set(group, target);
        }
        // Plotly puede restablecer la cámara al actualizar datos aunque el tamaño no cambie.
        const center = map.getCenter().toArray();
        if (Math.abs(map.getZoom() - target.zoom) > .001 ||
            Math.abs(center[0] - target.center[0]) > .00001 ||
            Math.abs(center[1] - target.center[1]) > .00001) {
            map.jumpTo({center: target.center, zoom: target.zoom});
        }
    }

    function fitMap(plot, width, height, graphId) {
        const layout = plot._fullLayout;
        const size = layout._size;
        const subplot = layout.map && layout.map._subplot;
        const map = subplot && subplot.map;
        if (!size || !map || typeof map.getContainer !== 'function') return;
        const domain = layout.map.domain;
        const canvas = map.getContainer();
        const w = Math.max(1, (width - size.l - size.r) * (domain.x[1] - domain.x[0]));
        const h = Math.max(1, (height - size.t - size.b) * (domain.y[1] - domain.y[0]));
        if (Math.abs(canvas.clientWidth - w) > 1 || Math.abs(canvas.clientHeight - h) > 1) {
            // El lienzo de MapLibre también debe abandonar sus dimensiones anteriores.
            canvas.style.width = w + 'px';
            canvas.style.height = h + 'px';
            map.resize();
        }
        fixedView(map, layout.meta && layout.meta.map_bounds, width, height, graphId);
    }
    function flush() {
        frame = null;
        const containers = Array.from(pending);
        pending.clear();
        containers.forEach(function (container) {
            const plot = container.querySelector('.js-plotly-plot');
            if (!plot || !plot._fullLayout || !container.getClientRects().length || !window.Plotly) return;
            const width = container.clientWidth;
            const height = container.clientHeight;
            if (width < 1 || height < 1) return;
            if (Math.abs(plot._fullLayout.width - width) > 1 ||
                Math.abs(plot._fullLayout.height - height) > 1) {
                // Dimensiones explícitas: también reajustan el lienzo de MapLibre.
                window.Plotly.relayout(plot, {width: width, height: height, autosize: false})
                    .then(function () { fitMap(plot, width, height, container.id); });
            } else {
                fitMap(plot, width, height, container.id);
            }
        });
    }
    const observer = new ResizeObserver(function (entries) {
        entries.forEach(function (entry) { queue(entry.target); });
    });
    function attach() {
        document.querySelectorAll('.dash-graph').forEach(function (container) {
            if (!observed.has(container)) {
                observed.add(container);
                observer.observe(container);
            }
            const plot = container.querySelector('.js-plotly-plot');
            if (plot && typeof plot.on === 'function' && !bound.has(plot)) {
                bound.add(plot);
                plot.on('plotly_afterplot', function () { queue(container); });
                queue(container);
            }
        });
    }
    new MutationObserver(attach).observe(document.documentElement, {childList: true, subtree: true});
    attach();
}());
