"""Small StatusNotifier watcher on the test bus. Exercise the exported menu via D-Bus."""
from gi.repository import Gio, GLib


class Tray:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.item = None
        iface = Gio.DBusNodeInfo.new_for_xml("""
          <node><interface name="org.kde.StatusNotifierWatcher">
            <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
            <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
          </interface></node>""").interfaces[0]
        self.bus.register_object("/StatusNotifierWatcher", iface, self.register,
                                 lambda *_: GLib.Variant("b", True))
        self.owned = False
        self.owner = Gio.bus_own_name_on_connection(
            self.bus, "org.kde.StatusNotifierWatcher", Gio.BusNameOwnerFlags.NONE,
            lambda *_: setattr(self, "owned", True), None)

    def register(self, bus, sender, path, interface, method, params, reply):
        address, = params.unpack()
        self.item = (sender, address) if address.startswith("/") else (address, "/StatusNotifierItem")
        reply.return_value(None)

    def pump(self):
        while GLib.MainContext.default().iteration(False):
            pass
        return self.owned

    def ready(self):
        return self.pump() and self.item is not None

    def call(self, path, interface, method, args):
        return self.bus.call_sync(self.item[0], path, interface, method, args, None,
                                  Gio.DBusCallFlags.NONE, 2000, None).unpack()

    def read_menu(self):
        self.path, = self.call(self.item[1], "org.freedesktop.DBus.Properties", "Get",
                               GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "Menu")))
        _, layout = self.call(self.path, "com.canonical.dbusmenu", "GetLayout",
                              GLib.Variant("(iias)", (0, 1, ["label"])))
        self.ids = {props["label"]: entry for entry, props, _ in layout[2] if "label" in props}
        assert len(self.ids) == 5, self.ids.keys()

    def click(self, label):
        self.call(self.path, "com.canonical.dbusmenu", "Event",
                  GLib.Variant("(isvu)", (self.ids[label], "clicked", GLib.Variant("i", 0), 0)))
