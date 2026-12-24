#include "enums.h"

int shade_apply(enum shade s, bind_mode m) {
    return (int)s + (int)m;
}
