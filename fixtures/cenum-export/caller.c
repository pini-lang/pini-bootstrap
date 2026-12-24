#include <stdint.h>
#include <stdio.h>
#include "calc.h"
int main(void) {
    calc_init();
    if (calc_pick(2) != 2) return 1;
    config_t *cfg = config_get();
    if (cfg == 0) return 2;
    if (cfg->current != 1) return 3;
    cfg->current = 2;
    if (calc_current() != 2) return 4;
    if (calc_pick(1) != 1) return 5;
    calc_shutdown();
    printf("caller-ok\n");
    return 0;
}
