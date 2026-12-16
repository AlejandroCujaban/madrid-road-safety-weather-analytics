/* Cerrar los menús abiertos solo al pulsar fuera de su propio selector. */
document.addEventListener('pointerdown', function (event) {
    document.querySelectorAll('.district-picker[open]').forEach(function (picker) {
        if (!picker.contains(event.target)) {
            picker.open = false;
        }
    });
});
