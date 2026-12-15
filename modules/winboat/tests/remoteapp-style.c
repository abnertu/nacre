#include "xfreerdp.h"
#include "xf_rail.h"
#include "xf_window.h"

#include <X11/Xutil.h>
#include <freerdp/update.h>
#include <freerdp/window.h>
#include <stdio.h>
#include <winpr/synch.h>
#include <winpr/wlog.h>

/* A second connection acts as the window manager: it receives the map request
 * of each managed window and maps the window, as a window manager does. */
typedef struct
{
	Display* display;
	Window requests[8];
	size_t count;
} WindowManager;

static void manage(xfContext* xfc, WindowManager* wm)
{
	XSync(xfc->display, False);
	XSync(wm->display, False);
	while (XPending(wm->display))
	{
		XEvent event = WINPR_C_ARRAY_INIT;
		XNextEvent(wm->display, &event);
		if (event.type != MapRequest)
			continue;
		if (wm->count < ARRAYSIZE(wm->requests))
			wm->requests[wm->count++] = event.xmaprequest.window;
		XMapWindow(wm->display, event.xmaprequest.window);
		XSync(wm->display, False);
	}
	XSync(xfc->display, False);
}

static size_t map_requests(const WindowManager* wm, Window window)
{
	size_t count = 0;
	for (size_t index = 0; index < wm->count; index++)
		count += wm->requests[index] == window;
	return count;
}

/* Send a hidden create order, then one order that shows the window with a style. */
static Window show_hidden(xfContext* xfc, WindowManager* wm, UINT32 windowId, UINT32 shownStyle,
                          UINT32 shownExStyle)
{
	rdpWindowUpdate* update = xfc->common.context.update->window;
	WINDOW_ORDER_INFO info = WINPR_C_ARRAY_INIT;
	WINDOW_STATE_ORDER state = WINPR_C_ARRAY_INIT;
	info.windowId = windowId;
	info.fieldFlags = WINDOW_ORDER_TYPE_WINDOW | WINDOW_ORDER_STATE_NEW | WINDOW_ORDER_FIELD_SHOW |
	                  WINDOW_ORDER_FIELD_STYLE;
	state.showState = WINDOW_HIDE;
	state.style = WS_POPUP | WS_SYSMENU;
	state.windowOffsetX = 40;
	state.windowOffsetY = 50;
	state.windowWidth = 200;
	state.windowHeight = 60;
	if (!update->WindowCreate(&xfc->common.context, &info, &state))
		return None;
	manage(xfc, wm);

	xfAppWindow* appWindow = xf_rail_get_window(xfc, windowId, FALSE, FALSE);
	if (!appWindow)
		return None;
	const Window window = appWindow->handle;
	xf_rail_return_window(appWindow, FALSE, FALSE);

	info.fieldFlags = WINDOW_ORDER_TYPE_WINDOW | WINDOW_ORDER_FIELD_SHOW | WINDOW_ORDER_FIELD_STYLE;
	state.showState = WINDOW_SHOW;
	state.style = shownStyle;
	state.extendedStyle = shownExStyle;
	if (!update->WindowUpdate(&xfc->common.context, &info, &state))
		return None;
	manage(xfc, wm);
	return window;
}

static BOOL viewable(xfContext* xfc, Window window, Bool* overrideRedirect)
{
	XWindowAttributes attributes = WINPR_C_ARRAY_INIT;
	if (!XGetWindowAttributes(xfc->display, window, &attributes))
		return FALSE;
	*overrideRedirect = attributes.override_redirect;
	return attributes.map_state == IsViewable;
}

static BOOL x_error;

/* An atom that a FreeRDP update adds to xf_setup_x11() stays None here, and a request with
 * it fails. Report such an error as a setup failure, not as a result of the test. */
static int report_x_error(Display* display, XErrorEvent* error)
{
	char text[128] = WINPR_C_ARRAY_INIT;
	XGetErrorText(display, error->error_code, text, sizeof(text));
	fprintf(stderr,
	        "Setup: X error \"%s\" on request %u; check the atoms of intern_atoms against "
	        "xf_setup_x11.\n",
	        text, error->request_code);
	x_error = TRUE;
	return 0;
}

static void intern_atoms(xfContext* xfc)
{
	/* The atoms that xf_setup_x11() interns; the two _NET_SUPPORTED ones stay None
	 * without a window manager, as they do there. */
	const struct
	{
		Atom* atom;
		const char* name;
	} atoms[] = {
		{ &xfc->XWAYLAND_MAY_GRAB_KEYBOARD, "_XWAYLAND_MAY_GRAB_KEYBOARD" },
		{ &xfc->NET_WM_ICON, "_NET_WM_ICON" },
		{ &xfc->MOTIF_WM_HINTS, "_MOTIF_WM_HINTS" },
		{ &xfc->NET_NUMBER_OF_DESKTOPS, "_NET_NUMBER_OF_DESKTOPS" },
		{ &xfc->NET_CURRENT_DESKTOP, "_NET_CURRENT_DESKTOP" },
		{ &xfc->NET_WORKAREA, "_NET_WORKAREA" },
		{ &xfc->NET_WM_STATE, "_NET_WM_STATE" },
		{ &xfc->NET_WM_STATE_MODAL, "_NET_WM_STATE_MODAL" },
		{ &xfc->NET_WM_STATE_STICKY, "_NET_WM_STATE_STICKY" },
		{ &xfc->NET_WM_STATE_MAXIMIZED_HORZ, "_NET_WM_STATE_MAXIMIZED_HORZ" },
		{ &xfc->NET_WM_STATE_MAXIMIZED_VERT, "_NET_WM_STATE_MAXIMIZED_VERT" },
		{ &xfc->NET_WM_STATE_SHADED, "_NET_WM_STATE_SHADED" },
		{ &xfc->NET_WM_STATE_HIDDEN, "_NET_WM_STATE_HIDDEN" },
		{ &xfc->NET_WM_STATE_FULLSCREEN, "_NET_WM_STATE_FULLSCREEN" },
		{ &xfc->NET_WM_STATE_ABOVE, "_NET_WM_STATE_ABOVE" },
		{ &xfc->NET_WM_STATE_BELOW, "_NET_WM_STATE_BELOW" },
		{ &xfc->NET_WM_STATE_DEMANDS_ATTENTION, "_NET_WM_STATE_DEMANDS_ATTENTION" },
		{ &xfc->NET_WM_FULLSCREEN_MONITORS, "_NET_WM_FULLSCREEN_MONITORS" },
		{ &xfc->NET_WM_NAME, "_NET_WM_NAME" },
		{ &xfc->NET_WM_PID, "_NET_WM_PID" },
		{ &xfc->NET_WM_WINDOW_TYPE, "_NET_WM_WINDOW_TYPE" },
		{ &xfc->NET_WM_WINDOW_TYPE_NORMAL, "_NET_WM_WINDOW_TYPE_NORMAL" },
		{ &xfc->NET_WM_WINDOW_TYPE_DIALOG, "_NET_WM_WINDOW_TYPE_DIALOG" },
		{ &xfc->NET_WM_WINDOW_TYPE_POPUP, "_NET_WM_WINDOW_TYPE_POPUP" },
		{ &xfc->NET_WM_WINDOW_TYPE_POPUP_MENU, "_NET_WM_WINDOW_TYPE_POPUP_MENU" },
		{ &xfc->NET_WM_WINDOW_TYPE_UTILITY, "_NET_WM_WINDOW_TYPE_UTILITY" },
		{ &xfc->NET_WM_WINDOW_TYPE_DROPDOWN_MENU, "_NET_WM_WINDOW_TYPE_DROPDOWN_MENU" },
		{ &xfc->NET_WM_STATE_SKIP_TASKBAR, "_NET_WM_STATE_SKIP_TASKBAR" },
		{ &xfc->NET_WM_STATE_SKIP_PAGER, "_NET_WM_STATE_SKIP_PAGER" },
		{ &xfc->NET_WM_MOVERESIZE, "_NET_WM_MOVERESIZE" },
		{ &xfc->NET_MOVERESIZE_WINDOW, "_NET_MOVERESIZE_WINDOW" },
		{ &xfc->UTF8_STRING, "UTF8_STRING" },
		{ &xfc->WM_PROTOCOLS, "WM_PROTOCOLS" },
		{ &xfc->WM_DELETE_WINDOW, "WM_DELETE_WINDOW" },
		{ &xfc->WM_STATE, "WM_STATE" },
		{ &xfc->NET_WM_ALLOWED_ACTIONS, "_NET_WM_ALLOWED_ACTIONS" },
		{ &xfc->NET_WM_ACTION_CLOSE, "_NET_WM_ACTION_CLOSE" },
		{ &xfc->NET_WM_ACTION_MINIMIZE, "_NET_WM_ACTION_MINIMIZE" },
		{ &xfc->NET_WM_ACTION_MOVE, "_NET_WM_ACTION_MOVE" },
		{ &xfc->NET_WM_ACTION_RESIZE, "_NET_WM_ACTION_RESIZE" },
		{ &xfc->NET_WM_ACTION_MAXIMIZE_HORZ, "_NET_WM_ACTION_MAXIMIZE_HORZ" },
		{ &xfc->NET_WM_ACTION_MAXIMIZE_VERT, "_NET_WM_ACTION_MAXIMIZE_VERT" },
		{ &xfc->NET_WM_ACTION_FULLSCREEN, "_NET_WM_ACTION_FULLSCREEN" },
		{ &xfc->NET_WM_ACTION_CHANGE_DESKTOP, "_NET_WM_ACTION_CHANGE_DESKTOP" },
	};
	for (size_t index = 0; index < ARRAYSIZE(atoms); index++)
		*atoms[index].atom = XInternAtom(xfc->display, atoms[index].name, False);
}

int main(void)
{
	int result = 1;
	xfContext xfc = WINPR_C_ARRAY_INIT;
	freerdp instance = WINPR_C_ARRAY_INIT;
	rdpUpdate update = WINPR_C_ARRAY_INIT;
	rdpWindowUpdate window_update = WINPR_C_ARRAY_INIT;
	RailClientContext rail = WINPR_C_ARRAY_INIT;
	WindowManager wm = WINPR_C_ARRAY_INIT;
	BOOL railReady = FALSE;

	xfc.common.context.settings = freerdp_settings_new(0);
	xfc.display = XOpenDisplay(nullptr);
	wm.display = XOpenDisplay(nullptr);
	xfc.mutex = CreateMutex(nullptr, FALSE, nullptr);
	if (!xfc.common.context.settings || !xfc.display || !wm.display || !xfc.mutex)
		goto done;

	XSetErrorHandler(report_x_error);
	XSelectInput(wm.display, DefaultRootWindow(wm.display), SubstructureRedirectMask);
	XSync(wm.display, False);

	instance.context = &xfc.common.context;
	xfc.common.context.instance = &instance;
	xfc.common.context.update = &update;
	update.window = &window_update;
	xfc.remote_app = TRUE;
	xfc.log = WLog_Get("com.freerdp.client.x11.test.nacre-remoteapp-style");
	xfc.screen_number = DefaultScreen(xfc.display);
	xfc.screen = ScreenOfDisplay(xfc.display, xfc.screen_number);
	xfc.workArea.x = 0;
	xfc.workArea.y = 0;
	xfc.workArea.width = WINPR_ASSERTING_INT_CAST(UINT32, WidthOfScreen(xfc.screen));
	xfc.workArea.height = WINPR_ASSERTING_INT_CAST(UINT32, HeightOfScreen(xfc.screen));
	xfc.decorations = TRUE;
	intern_atoms(&xfc);

	/* The RemoteApp branch of xf_create_window(). */
	XVisualInfo vinfo = WINPR_C_ARRAY_INIT;
	if (XMatchVisualInfo(xfc.display, xfc.screen_number, 32, TrueColor, &vinfo))
	{
		xfc.depth = 32;
		xfc.visual = vinfo.visual;
		xfc.attribs.colormap = xfc.colormap = XCreateColormap(
		    xfc.display, DefaultRootWindow(xfc.display), vinfo.visual, AllocNone);
	}
	else
	{
		xfc.depth = DefaultDepthOfScreen(xfc.screen);
		xfc.visual = DefaultVisual(xfc.display, xfc.screen_number);
		xfc.attribs.colormap = xfc.colormap = DefaultColormap(xfc.display, xfc.screen_number);
	}
	xfc.attribs.bit_gravity = NorthWestGravity;
	xfc.attribs.win_gravity = NorthWestGravity;
	xfc.attribs.backing_store = Always;
	xfc.attribs_mask = CWBackPixel | CWBackingStore | CWOverrideRedirect | CWColormap |
	                   CWBorderPixel | CWWinGravity | CWBitGravity;
	xfc.drawable = xf_CreateDummyWindow(&xfc);
	if (!xfc.drawable || !xf_rail_init(&xfc, &rail))
		goto done;
	railReady = TRUE;
	manage(&xfc, &wm);

	Bool overrideRedirect = False;
	const Window tool = show_hidden(&xfc, &wm, 1, WS_POPUP | WS_SYSMENU, WS_EX_TOOLWINDOW);
	if (tool == None)
	{
		fprintf(stderr, "The orders of the tool window failed.\n");
		goto done;
	}
	if (map_requests(&wm, tool) != 0)
	{
		fprintf(stderr, "The window manager got %zu map requests for the tool window.\n",
		        map_requests(&wm, tool));
		goto done;
	}
	if (!viewable(&xfc, tool, &overrideRedirect) || !overrideRedirect)
	{
		fprintf(stderr, "The tool window is not a viewable override-redirect window.\n");
		goto done;
	}

	const Window plain = show_hidden(&xfc, &wm, 2, WS_POPUP | WS_SYSMENU, 0);
	if (plain == None || map_requests(&wm, plain) != 1 ||
	    !viewable(&xfc, plain, &overrideRedirect) || overrideRedirect)
	{
		fprintf(stderr, "The plain window did not stay a managed window.\n");
		goto done;
	}
	XSync(xfc.display, False);
	result = x_error ? 1 : 0;
done:
	if (railReady)
		xf_rail_uninit(&xfc, &rail);
	if (xfc.drawable)
		XDestroyWindow(xfc.display, xfc.drawable);
	if (wm.display)
		XCloseDisplay(wm.display);
	if (xfc.display)
		XCloseDisplay(xfc.display);
	if (xfc.mutex)
		CloseHandle(xfc.mutex);
	freerdp_settings_free(xfc.common.context.settings);
	return result;
}
