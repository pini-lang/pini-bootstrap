enum shade { SHADE_DARK, SHADE_LIGHT = 4, SHADE_MID };
typedef enum { MODE_OFF, MODE_ON = 9 } bind_mode;
enum neg { NEG_LO = -4, NEG_STEP };
enum flag_bits : _Bool { FLAG_OFF = 0, FLAG_ON = 1 };
enum wide_under : __int128 { WIDE_A = 1 };
enum unsigned_under : unsigned int { U_A = 1 };
enum { ANON_ONLY = 1 };
typedef enum shade shade_alias;

int shade_apply(enum shade s, bind_mode m);
