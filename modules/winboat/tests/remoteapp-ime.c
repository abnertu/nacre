#include "xf_keyboard.h"

#include <X11/keysym.h>
#include <dlfcn.h>
#include <freerdp/input.h>
#include <freerdp/scancode.h>
#include <locale.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

/* The RDP input that one scenario expects before Escape. The exit status depends on this
 * input alone; the context lines on stdout only synchronize the harness. */
typedef struct
{
	const char* name;
	const DWORD* keys;
	size_t keyCount;
	const UINT16* text;
	size_t textCount;
	/* Whether Xlib refuses the instantiate callback, so the patch cannot watch. */
	BOOL refuseWatch;
} Scenario;

static const DWORD compose_keys[] = {
	RDP_SCANCODE_KEY_A, RDP_SCANCODE_BACKSPACE, RDP_SCANCODE_DELETE,
	RDP_SCANCODE_BACKSPACE, RDP_SCANCODE_DELETE, RDP_SCANCODE_BACKSPACE, RDP_SCANCODE_DELETE,
};
/* Without a context, xf_keyboard_send_key opens an XIM for each key. That open
 * fails while no input method server runs, so each key goes as a scan code. */
static const DWORD absent_keys[] = {
	RDP_SCANCODE_KEY_A,
	RDP_SCANCODE_BACKSPACE,
	RDP_SCANCODE_DELETE,
};
static const UINT16 composed_text[] = { 0x4f60, 0x597d };
static const Scenario scenarios[] = {
	{ "compose", compose_keys, ARRAYSIZE(compose_keys), composed_text, ARRAYSIZE(composed_text),
	  FALSE },
	{ "absent", absent_keys, ARRAYSIZE(absent_keys), nullptr, 0, FALSE },
	{ "restart", nullptr, 0, composed_text, ARRAYSIZE(composed_text), FALSE },
	{ "unwatched", nullptr, 0, composed_text, ARRAYSIZE(composed_text), TRUE },
};
static const KeySym mapped_symbols[] = { XK_a, XK_BackSpace, XK_Delete };
static const DWORD mapped_keys[] = { RDP_SCANCODE_KEY_A, RDP_SCANCODE_BACKSPACE,
	                                 RDP_SCANCODE_DELETE };

static const Scenario* scenario;
static size_t key_index;
static size_t text_index;
static BOOL valid = TRUE;
static XIC last_context;
static unsigned int contexts;

/* Xlib can refuse the callback, for example without a locale database. The patch then
 * opens the input method at each focus. */
Bool XRegisterIMInstantiateCallback(Display* display, struct _XrmHashBucketRec* rdb,
                                    char* resName, char* resClass, XIDProc callback,
                                    XPointer clientData)
{
	if (scenario && scenario->refuseWatch)
		return False;
	Bool (*registerCallback)(Display*, struct _XrmHashBucketRec*, char*, char*, XIDProc,
	                         XPointer) = nullptr;
	*(void**)&registerCallback = dlsym(RTLD_NEXT, "XRegisterIMInstantiateCallback");
	return registerCallback &&
	       registerCallback(display, rdb, resName, resClass, callback, clientData);
}

BOOL freerdp_input_send_keyboard_event_ex(rdpInput* input, BOOL down, BOOL repeat, DWORD code)
{
	(void)input;
	if (key_index / 2 >= scenario->keyCount || scenario->keys[key_index / 2] != code ||
	    down != (key_index % 2 == 0) || (down && repeat))
	{
		fprintf(stderr, "Unexpected scan code 0x%x (down %d) at event %zu.\n", code, down,
		        key_index);
		valid = FALSE;
	}
	key_index++;
	return valid;
}

BOOL freerdp_input_send_unicode_keyboard_event(rdpInput* input, UINT16 flags, UINT16 code)
{
	(void)input;
	if (text_index / 2 >= scenario->textCount || scenario->text[text_index / 2] != code ||
	    flags != (text_index % 2 == 0 ? 0 : KBD_FLAGS_RELEASE))
	{
		fprintf(stderr, "Unexpected Unicode unit 0x%x (flags 0x%x) at event %zu.\n", code,
		        flags, text_index);
		valid = FALSE;
	}
	text_index++;
	return valid;
}

/* Report each change of the patch's input context on stdout for the harness. */
static void report_context(const xfContext* xfc)
{
	if (xfc->remoteImeContext == last_context)
		return;
	last_context = xfc->remoteImeContext;
	if (!last_context)
		puts("XIM context lost");
	else if (++contexts == 1)
		puts("XIM ready");
	else
		printf("XIM context %u\n", contexts);
	fflush(stdout);
}

/* Wait until the XIM selection of XMODIFIERS has an owner, or has none. */
static int wait_for_im_owner(const char* state)
{
	const BOOL present = strcmp(state, "present") == 0;
	const char* modifiers = getenv("XMODIFIERS");
	const char* name = modifiers ? strstr(modifiers, "@im=") : nullptr;
	if ((!present && strcmp(state, "absent") != 0) || !name || !name[4])
	{
		fprintf(stderr, "Usage: XMODIFIERS=@im=<name> --im-owner present|absent\n");
		return 2;
	}
	char selection[256] = WINPR_C_ARRAY_INIT;
	(void)snprintf(selection, sizeof(selection), "@server=%.*s", (int)strcspn(name + 4, "@"),
	               name + 4);
	Display* display = XOpenDisplay(nullptr);
	if (!display)
		return 1;
	const Atom atom = XInternAtom(display, selection, False);
	int result = 1;
	for (int attempt = 0; attempt < 100; attempt++)
	{
		if ((XGetSelectionOwner(display, atom) != None) == present)
		{
			result = 0;
			break;
		}
		const struct timespec delay = { .tv_sec = 0, .tv_nsec = 100000000 };
		nanosleep(&delay, nullptr);
	}
	XCloseDisplay(display);
	return result;
}

/* Give the focus to a window, or to the root with "root", as a window manager does. */
static int focus(const char* id)
{
	Display* display = XOpenDisplay(nullptr);
	if (!display)
		return 1;
	if (strcmp(id, "root") == 0)
		XSetInputFocus(display, PointerRoot, RevertToPointerRoot, CurrentTime);
	else
		XSetInputFocus(display, (Window)strtoul(id, nullptr, 0), RevertToParent, CurrentTime);
	XSync(display, False);
	XCloseDisplay(display);
	return 0;
}

int main(int argc, char** argv)
{
	if (argc == 3 && strcmp(argv[1], "--im-owner") == 0)
		return wait_for_im_owner(argv[2]);
	if (argc == 3 && strcmp(argv[1], "--focus") == 0)
		return focus(argv[2]);
	for (size_t index = 0; argc == 2 && index < ARRAYSIZE(scenarios); index++)
	{
		if (strcmp(argv[1], scenarios[index].name) == 0)
			scenario = &scenarios[index];
	}
	if (!scenario)
	{
		fprintf(stderr,
		        "Usage: %s compose|absent|restart|unwatched | --im-owner present|absent | "
		        "--focus <window>|root\n",
		        argv[0]);
		return 2;
	}

	int result = 1;
	xfContext xfc = WINPR_C_ARRAY_INIT;
	rdpInput input = WINPR_C_ARRAY_INIT;
	xfc.common.context.input = &input;
	xfc.remote_app = TRUE;
	xfc.display = XOpenDisplay(nullptr);
	xfc.common.context.settings = freerdp_settings_new(0);
	if (!xfc.display || !xfc.common.context.settings || !setlocale(LC_ALL, ""))
		goto done;
	if (!freerdp_settings_set_bool(xfc.common.context.settings, FreeRDP_UnicodeInput, TRUE))
		goto done;

	for (size_t index = 0; index < ARRAYSIZE(mapped_symbols); index++)
		xfc.X11_KEYCODE_TO_VIRTUAL_SCANCODE[XKeysymToKeycode(xfc.display, mapped_symbols[index])] =
		    mapped_keys[index];
	xfc.modifierMap = XGetModifierMapping(xfc.display);
	if (!xfc.modifierMap)
		goto done;

	Window window = XCreateSimpleWindow(xfc.display, DefaultRootWindow(xfc.display),
	                                   10, 10, 500, 180, 0, 0, 0);
	XSelectInput(xfc.display, window, KeyPressMask | KeyReleaseMask | FocusChangeMask);
	XMapWindow(xfc.display, window);
	XSetInputFocus(xfc.display, window, RevertToParent, CurrentTime);
	xf_keyboard_ime_focus(&xfc, window);
	printf("XIM window 0x%lx\n", (unsigned long)window);
	report_context(&xfc);
	if (!xfc.remoteImeContext)
	{
		fprintf(stderr, "Could not open the Chewing XIM context.\n");
		goto done;
	}

	for (;;)
	{
		XEvent event = WINPR_C_ARRAY_INIT;
		XNextEvent(xfc.display, &event);
		const int handled = xf_keyboard_ime_event(&xfc, &event);
		report_context(&xfc);
		if (handled < 0)
			break;
		if (!handled && (event.type == FocusIn || event.type == FocusOut))
		{
			xf_keyboard_ime_focus(&xfc, event.type == FocusIn ? window : None);
			report_context(&xfc);
		}
		if (handled || (event.type != KeyPress && event.type != KeyRelease))
			continue;
		const KeySym keysym = XLookupKeysym(&event.xkey, 0);
		if (event.type == KeyPress)
		{
			if (keysym == XK_Escape)
			{
				if (valid && key_index == scenario->keyCount * 2 &&
				    text_index == scenario->textCount * 2)
					result = 0;
				break;
			}
			xf_keyboard_key_press(&xfc, &event.xkey, keysym);
		}
		else
			xf_keyboard_key_release(&xfc, &event.xkey, keysym);
		report_context(&xfc);
	}
	if (result)
		fprintf(stderr,
		        "Unexpected RDP input (%zu scan code events, %zu Unicode events).\n", key_index,
		        text_index);
done:
	xf_keyboard_free(&xfc);
	freerdp_settings_free(xfc.common.context.settings);
	if (xfc.display)
		XCloseDisplay(xfc.display);
	return result;
}
