package dev.alprobe;

import cpw.mods.fml.common.Mod;
import cpw.mods.fml.common.event.FMLPostInitializationEvent;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.*;
import net.minecraft.client.multiplayer.ServerData;

import java.io.*;
import java.lang.reflect.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.Future;

/** Test-only GUI driver mod (never shipped in AschersLink). Opens screens, clicks buttons, types keys. */
@Mod(modid = "alguiprobe", name = "ALGuiProbe", version = "1.0")
public class AlGuiProbe {
    private ServerSocket server;
    public static final long[] TIMER_NS = new long[32];
    public static final long[] TIMER_CALLS = new long[32];
    public static final long[] TRANSFORM_HITS = new long[32];
    public static volatile String timerRegInfo = "not-registered";
    public static volatile long transformCallsTotal = 0;

    public static volatile String pingRegInfo = "not-tried";
    private static volatile Thread pingThread;

    public AlGuiProbe() {
        try {
            Object cl = Class.forName("net.minecraft.launchwrapper.Launch").getField("classLoader").get(null);
            cl.getClass().getMethod("registerTransformer", String.class).invoke(cl, "dev.alprobe.AlPingTransformer");
            pingRegInfo = "ok";
        } catch (Throwable t) {
            pingRegInfo = "err:" + t;
        }
    }

    public static void timerHit(int id, long startNs) {
        long d = System.nanoTime() - startNs;
        synchronized (TIMER_NS) {
            TIMER_NS[id] += d;
            TIMER_CALLS[id] += 1;
        }
    }

    /** Test-only LaunchWrapper bracket timer on specific Keel/Java encode entry points. */
    public static class TimerTransformer implements net.minecraft.launchwrapper.IClassTransformer {
        private static final String[][] TARGETS = {
            {"dev/keel/netty/chunk/ChunkCache", "encode", "(Lio/netty/channel/Channel;Lio/netty/buffer/ByteBuf;IILdev/keel/netty/chunk/ChunkCache$Format;)V"}, // id 0
            {"dev/keel/netty/play/PlayCompression", "encode", "(Ljava/lang/String;Lio/netty/buffer/ByteBuf;)V"}, // id 1
            {"dev/keel/core/nativeio/NativeSession", "write", "(Ljava/nio/ByteBuffer;II)I"}, // id 2 (Java wrapper of sessionWrite JNI)
            {"dev/keel/core/nativeio/QuicConnection", "writeSession", "(Ldev/keel/core/nativeio/NativeSession;Ljava/nio/ByteBuffer;Z)I"}, // id 3 (Java wrapper of quicWriteSession JNI)
            {"dev/keel/core/nativeio/NativeGrid", "transform", "(IZZ)Ljava/nio/ByteBuffer;"}, // id 4 (Java wrapper of gridTransform JNI)
            {"dev/ascherslink/legacy/fcc/LibDeflateDeflater", "deflate", "([BII)I"}, // id 5
            {"dev/keel/netty/chunk/ChunkLayout", "parse", null}, // id 6
            {"dev/keel/netty/play/PlayCompression", "encode", "(Lio/netty/channel/Channel;Ljava/lang/String;Lio/netty/buffer/ByteBuf;)V"}, // id 7 static entry
        };

        public TimerTransformer() {}

        public byte[] transform(String name, String transformedName, byte[] basicClass) {
            transformCallsTotal++;
            if (basicClass == null) return null;
            for (int i = 0; i < TARGETS.length; i++) {
                if (TARGETS[i][0].equals(transformedName) || TARGETS[i][0].equals(name)) {
                    try {
                        byte[] out = weave(basicClass, i);
                        TRANSFORM_HITS[i] = out != null ? 1 : -1;
                        return out != null ? out : basicClass;
                    } catch (Throwable t) {
                        TRANSFORM_HITS[i] = -99;
                        return basicClass;
                    }
                }
            }
            return basicClass;
        }

        private byte[] weave(byte[] clsBytes, final int targetIdx) {
            org.objectweb.asm.ClassReader cr = new org.objectweb.asm.ClassReader(clsBytes);
            org.objectweb.asm.ClassWriter cw = new org.objectweb.asm.ClassWriter(cr, org.objectweb.asm.ClassWriter.COMPUTE_MAXS);
            final String targetMethod = TARGETS[targetIdx][1];
            final String targetDesc = TARGETS[targetIdx][2];
            org.objectweb.asm.ClassVisitor cv = new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM5, cw) {
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String mname, String mdesc, String sig, String[] ex) {
                    org.objectweb.asm.MethodVisitor mv = super.visitMethod(access, mname, mdesc, sig, ex);
                    boolean match = mname.equals(targetMethod) && (targetDesc == null || targetDesc.equals(mdesc))
                            && (access & org.objectweb.asm.Opcodes.ACC_NATIVE) == 0;
                    if (!match) return mv;
                    return new org.objectweb.asm.commons.AdviceAdapter(org.objectweb.asm.Opcodes.ASM5, mv, access, mname, mdesc) {
                        private int startVar;
                        private int retVar;
                        protected void onMethodEnter() {
                            mv.visitMethodInsn(org.objectweb.asm.Opcodes.INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false);
                            startVar = newLocal(org.objectweb.asm.Type.LONG_TYPE);
                            storeLocal(startVar);
                        }
                        protected void onMethodExit(int opcode) {
                            if (opcode == org.objectweb.asm.Opcodes.ATHROW) return;
                            org.objectweb.asm.Type ty = null;
                            if (opcode == org.objectweb.asm.Opcodes.LRETURN) ty = org.objectweb.asm.Type.LONG_TYPE;
                            else if (opcode == org.objectweb.asm.Opcodes.DRETURN) ty = org.objectweb.asm.Type.DOUBLE_TYPE;
                            else if (opcode == org.objectweb.asm.Opcodes.FRETURN) ty = org.objectweb.asm.Type.FLOAT_TYPE;
                            else if (opcode == org.objectweb.asm.Opcodes.ARETURN) ty = org.objectweb.asm.Type.getObjectType("java/lang/Object");
                            else if (opcode == org.objectweb.asm.Opcodes.IRETURN) ty = org.objectweb.asm.Type.INT_TYPE;
                            if (ty != null) {
                                retVar = newLocal(ty);
                                storeLocal(retVar);
                            }
                            mv.visitLdcInsn(targetIdx);
                            loadLocal(startVar);
                            mv.visitMethodInsn(org.objectweb.asm.Opcodes.INVOKESTATIC, "dev/alprobe/AlGuiProbe", "timerHit", "(IJ)V", false);
                            if (ty != null) loadLocal(retVar);
                        }
                    };
                }
            };
            cr.accept(cv, 0);
            return cw.toByteArray();
        }
    }

    private void registerTimerTransformer() {
        try {
            Object cl = Class.forName("net.minecraft.launchwrapper.Launch").getField("classLoader").get(null);
            cl.getClass().getMethod("registerTransformer", String.class)
                    .invoke(cl, "dev.alprobe.AlGuiProbe$TimerTransformer");
            timerRegInfo = "registered-via-string-ok";
        } catch (Throwable t) {
            timerRegInfo = "err:" + t;
        }
    }

    @Mod.EventHandler
    public void init(FMLPostInitializationEvent event) {
        if (cpw.mods.fml.common.FMLCommonHandler.instance().getSide() != cpw.mods.fml.relauncher.Side.CLIENT) return;
        int port = Integer.getInteger("alguiprobe.port", 29001);
        Thread t = new Thread(() -> runServer(port), "ALGuiProbe-Socket");
        t.setDaemon(true);
        t.start();
    }

    private void runServer(int port) {
        try {
            server = new ServerSocket(port, 8, InetAddress.getByName("127.0.0.1"));
            while (!server.isClosed()) {
                final Socket s = server.accept();
                Thread w = new Thread(() -> handle(s), "ALGuiProbe-Conn");
                w.setDaemon(true);
                w.start();
            }
        } catch (Throwable t) {
            System.err.println("[ALGuiProbe] socket server stopped: " + t);
        }
    }

    private void handle(Socket s) {
        try (Socket sock = s;
             BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8));
             OutputStream out = sock.getOutputStream()) {
            String line;
            while ((line = in.readLine()) != null) {
                String reply;
                try { reply = dispatch(line.trim()); }
                catch (Throwable t) {
                    t.printStackTrace(System.err);
                    Throwable root = t;
                    while (root.getCause() != null && root.getCause() != root) root = root.getCause();
                    reply = "ERR " + t + " | ROOT=" + root.getClass().getName() + ": " + root.getMessage();
                }
                out.write((reply + "\n").getBytes(StandardCharsets.UTF_8));
                out.flush();
            }
        } catch (Throwable ignored) {
        }
    }

    private String dispatch(String cmd) throws Exception {
        if (cmd.equals("PING")) return "OK";
        if (cmd.startsWith("OPEN ")) {
            String kind = cmd.substring(5).trim();
            runMain(() -> {
                try { open(kind); } catch (Exception e) { throw new RuntimeException(e); }
            });
            Thread.sleep(300);
            return "OK " + screenInfo();
        }
        if (cmd.startsWith("CLICK ")) {
            int id = Integer.parseInt(cmd.substring(6).trim());
            runMain(() -> { try { click(id); } catch (Exception e) { throw new RuntimeException(e); } });
            Thread.sleep(300);
            return "OK " + screenInfo();
        }
        if (cmd.startsWith("KEY ")) {
            String[] p = cmd.split("\\s+");
            int key = Integer.parseInt(p[1]);
            char ch = p.length > 2 && p[2].length() > 0 ? p[2].charAt(0) : (char) key;
            runMain(() -> {
                try {
                    GuiScreen g = mc().field_71462_r;
                    if (g == null) return;
                    Method m = GuiScreen.class.getDeclaredMethod("func_73869_a", char.class, int.class);
                    m.setAccessible(true);
                    m.invoke(g, ch, key);
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            Thread.sleep(200);
            return "OK " + screenInfo();
        }
        if (cmd.startsWith("MOUSE ")) {
            String[] p = cmd.split("\\s+");
            int x = Integer.parseInt(p[1]), y = Integer.parseInt(p[2]), b = Integer.parseInt(p[3]);
            runMain(() -> {
                try {
                    GuiScreen g = mc().field_71462_r;
                    if (g == null) return;
                    Method m = GuiScreen.class.getDeclaredMethod("func_73864_a", int.class, int.class, int.class);
                    m.setAccessible(true);
                    m.invoke(g, x, y, b);
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            Thread.sleep(200);
            return "OK";
        }
        if (cmd.startsWith("SETF ")) {
            String[] p = cmd.split("\\s+", 3);
            String fname = p[1];
            String val = p.length > 2 ? p[2] : "";
            Field f = Class.forName("dev.ascherslink.legacy.gui.LanGuiHelper").getDeclaredField("SHARE");
            f.setAccessible(true);
            java.util.Map<?, ?> map = (java.util.Map<?, ?>) f.get(null);
            Object st = map.get(mc().field_71462_r);
            if (st == null) return "ERR no share state";
            Field tf = st.getClass().getDeclaredField(fname);
            tf.setAccessible(true);
            GuiTextField box = (GuiTextField) tf.get(st);
            box.func_146180_a(val);
            return "OK set " + fname + "=" + box.func_146179_b();
        }
        if (cmd.equals("SIM_DROP")) {
            try {
                Object ch = Class.forName("dev.ascherslink.legacy.AschersLink").getMethod("primaryClientChannel").invoke(null);
                if (ch instanceof io.netty.channel.Channel) {
                    ((io.netty.channel.Channel) ch).close();
                    return "OK closed primaryClientChannel " + ch.getClass().getSimpleName();
                }
            } catch (Throwable t) {
                System.err.println("[AlGuiProbe] primaryClientChannel failed: " + t);
            }
            Object nm = field(mc(), "field_71453_ak").get(mc());
            if (nm == null) {
                // Find NetHandlerPlayClient on EntityClientPlayerMP, then NetworkManager inside it.
                Object player = mc().field_71439_g;
                if (player != null) {
                    for (Class<?> c = player.getClass(); c != null && nm == null; c = c.getSuperclass()) {
                        for (Field ff : c.getDeclaredFields()) {
                            ff.setAccessible(true);
                            Object v = ff.get(player);
                            if (v != null && v.getClass().getName().startsWith("net.minecraft.network.NetHandlerPlayClient")) {
                                for (Class<?> c2 = v.getClass(); c2 != null && nm == null; c2 = c2.getSuperclass()) {
                                    for (Field f2 : c2.getDeclaredFields()) {
                                        f2.setAccessible(true);
                                        if (f2.getType().getName().equals("net.minecraft.network.NetworkManager")) {
                                            nm = f2.get(v);
                                            if (nm != null) break;
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            if (nm == null) return "ERR no networkManager found";
            Object ch = null;
            for (Class<?> c = nm.getClass(); c != null && ch == null; c = c.getSuperclass()) {
                for (Field ff : c.getDeclaredFields()) {
                    ff.setAccessible(true);
                    Object v = ff.get(nm);
                    if (v instanceof io.netty.channel.Channel) { ch = v; break; }
                }
            }
            if (!(ch instanceof io.netty.channel.Channel)) return "ERR no netty channel on nm " + nm.getClass();
            ((io.netty.channel.Channel) ch).close();
            return "OK closed channel " + ch.getClass().getSimpleName();
        }
        if (cmd.equals("FLY")) {
            setFlyMain();
            return "OK";
        }
        if (cmd.startsWith("SETAUTORE ")) {
            boolean v = Boolean.parseBoolean(cmd.substring(9).trim());
            Class.forName("dev.ascherslink.legacy.config.AsConfig")
                    .getMethod("setAutoReconnect", boolean.class).invoke(null, v);
            return "OK";
        }
        if (cmd.equals("ONLINE")) {
            final String[] out = new String[1];
            runMain(() -> {
                try {
                    Object srv = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71276_C").invoke(null);
                    if (srv == null) { out[0] = "none"; return; }
                    Object scm = srv.getClass().getMethod("func_71203_ab").invoke(srv);
                    java.util.List<?> list = (java.util.List<?>) scm.getClass().getField("field_72404_b").get(scm);
                    StringBuilder sb = new StringBuilder();
                    for (Object p : list) {
                        String name = String.valueOf(p.getClass().getMethod("func_70005_c_").invoke(p));
                        sb.append(name).append(' ');
                    }
                    out[0] = sb.toString().trim();
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            return "OK " + out[0];
        }
        if (cmd.startsWith("SETVD ")) {
            int vd = Integer.parseInt(cmd.substring(6).trim());
            Class<?> ac = Class.forName("dev.ascherslink.legacy.config.AsConfig");
            ac.getMethod("setViewDistance", int.class).invoke(null, vd);
            Object now = ac.getMethod("viewDistance").invoke(null);
            return "OK viewDistance=" + now;
        }
        if (cmd.equals("POS")) {
            Object p = mc().field_71439_g;
            if (p == null) return "OK none";
            return String.format(java.util.Locale.ROOT, "OK %.1f %.1f %.1f",
                    p.getClass().getField("field_70165_t").getDouble(p),
                    p.getClass().getField("field_70163_u").getDouble(p),
                    p.getClass().getField("field_70161_v").getDouble(p));
        }
        if (cmd.startsWith("RUNCONSOLE ")) {
            final String line = cmd.substring(11).trim();
            final Object[] out = new Object[1];
            runMain(() -> {
                try {
                    Class<?> msCls = Class.forName("net.minecraft.server.MinecraftServer");
                    Object srv = msCls.getMethod("func_71276_C").invoke(null);
                    if (srv == null) throw new IllegalStateException("no server running");
                    Object icm = msCls.getMethod("func_71187_D").invoke(srv);
                    Class<?> senderCls = Class.forName("net.minecraft.command.ICommandSender");
                    out[0] = icm.getClass().getMethod("func_71556_a", senderCls, String.class).invoke(icm, srv, line);
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            return "OK ret=" + out[0];
        }
        if (cmd.equals("STATE")) return screenInfo();
        if (cmd.startsWith("KEELCFG ")) {
            String key = cmd.substring(8).trim();
            Object settings = Class.forName("dev.keel.legacy.LegacyNetwork").getMethod("settings").invoke(null);
            java.lang.reflect.Method tm = settings.getClass().getDeclaredMethod("toProperties");
            tm.setAccessible(true);
            java.util.Properties p = (java.util.Properties) tm.invoke(settings);
            return "OK " + p.getProperty(key, "");
        }
        if (cmd.equals("LANINFO")) {
            final String[] out = new String[1];
            runMain(() -> {
                try {
                    Object isrv = mc().getClass().getMethod("func_71401_C").invoke(mc());
                    if (isrv == null) { out[0] = "OK noserver"; return; }
                    int port = ((Integer) isrv.getClass().getMethod("func_110455_j").invoke(isrv)).intValue();
                    boolean online = ((Boolean) isrv.getClass().getMethod("func_71266_T").invoke(isrv)).booleanValue();
                    out[0] = "OK port=" + port + " online=" + online;
                } catch (Exception e) { out[0] = "OK err=" + e.getMessage(); }
            });
            return out[0];
        }
        if (cmd.startsWith("PINGSTART")) {
            String[] pargs = cmd.substring(9).trim().split("\\s+");
            final int intervalMs = Integer.parseInt(pargs[0].trim());
            final String targetUser = pargs.length > 1 ? pargs[1].trim() : "ALTestClient1";
            AlPingTracker.running = false;
            if (pingThread != null) { try { pingThread.join(800); } catch (InterruptedException ignored) {} }
            final Object[] holder = new Object[3];
            runMain(() -> {
                try {
                    Object srv = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71276_C").invoke(null);
                    Object scm = srv.getClass().getMethod("func_71203_ab").invoke(srv);
                    Object sp = scm.getClass().getMethod("func_152612_a", String.class).invoke(scm, targetUser);
                    if (sp == null) return;
                    Object nh = field(sp, "field_71135_a").get(sp);
                    Object nm = nh.getClass().getField("field_147371_a").get(nh);
                    java.lang.reflect.Method sendM = nm.getClass().getMethod("func_150725_a",
                            Class.forName("net.minecraft.network.Packet"), io.netty.util.concurrent.GenericFutureListener[].class);
                    holder[0] = nm;
                    holder[1] = sendM;
                } catch (Throwable t) {
                    holder[2] = t.toString();
                }
            });
            if (holder[0] == null || holder[1] == null) return "ERR ping target missing " + holder[2];
            final Object nmObj = holder[0];
            final java.lang.reflect.Method sendM = (java.lang.reflect.Method) holder[1];
            AlPingTracker.reset();
            AlPingTracker.running = true;
            pingThread = new Thread(() -> {
                int seq = 0;
                while (AlPingTracker.running) {
                    try {
                        int id = -1000000 - (seq++ % 900000);
                        AlPingTracker.SENT.put(Integer.valueOf(id), System.nanoTime());
                        AlPingTracker.sentCount++;
                        Object pkt = Class.forName("net.minecraft.network.play.server.S00PacketKeepAlive")
                                .getConstructor(int.class).newInstance(Integer.valueOf(id));
                        sendM.invoke(nmObj, pkt, new io.netty.util.concurrent.GenericFutureListener[0]);
                    } catch (Throwable ignored) {}
                    try { Thread.sleep(intervalMs); } catch (InterruptedException e) { break; }
                }
            }, "al-ping-sender");
            pingThread.setDaemon(true);
            pingThread.start();
            return "OK started reg=" + pingRegInfo;
        }
        if (cmd.equals("PINGSTOP")) {
            AlPingTracker.running = false;
            if (pingThread != null) { try { pingThread.join(1200); } catch (InterruptedException ignored) {} pingThread = null; }
            try { Thread.sleep(250); } catch (InterruptedException ignored) {}
            return "OK " + AlPingTracker.summary();
        }
        if (cmd.equals("QSTATS")) {
            final String[] out = new String[1];
            runMain(() -> {
                try {
                    Class<?> cmCls = Class.forName("dev.keel.netty.ConnectionMetrics");
                    Object m = null;
                    try {
                        Field cf = Class.forName("dev.keel.legacy.StreamTotals").getDeclaredField("client");
                        cf.setAccessible(true);
                        m = cf.get(null);
                    } catch (Throwable ignored) {}
                    if (m == null) {
                        try {
                            Object ch = Class.forName("dev.ascherslink.legacy.AschersLink")
                                    .getMethod("primaryClientChannel").invoke(null);
                            if (ch != null) m = cmCls.getMethod("of", Class.forName("io.netty.channel.Channel")).invoke(null, ch);
                        } catch (Throwable ignored) {}
                    }
                    if (m == null) {
                        Object nmObj = findClientNetworkManager();
                        if (nmObj != null) {
                            for (Class<?> c = nmObj.getClass(); c != null && m == null; c = c.getSuperclass()) {
                                for (Field f : c.getDeclaredFields()) {
                                    if (f.getType().getName().equals("io.netty.channel.Channel")) {
                                        f.setAccessible(true);
                                        Object v = f.get(nmObj);
                                        if (v != null) m = cmCls.getMethod("of", Class.forName("io.netty.channel.Channel")).invoke(null, v);
                                    }
                                }
                            }
                        }
                    }
                    if (m == null) { out[0] = "none"; return; }
                    StringBuilder sb = new StringBuilder();
                    sb.append("transport=").append(String.valueOf(cmCls.getMethod("transport").invoke(m)).replace(' ', '_'));
                    sb.append(" optimized=").append(cmCls.getMethod("optimized").invoke(m));
                    sb.append(" firstChunkMs=").append(cmCls.getMethod("firstChunkMillis").invoke(m));
                    sb.append(" streamRx=").append(cmCls.getMethod("streamBytesReceived").invoke(m));
                    sb.append(" vanillaRx=").append(cmCls.getMethod("vanillaBytesReceived").invoke(m));
                    sb.append(" streamTx=").append(cmCls.getMethod("streamBytesSent").invoke(m));
                    sb.append(" vanillaTx=").append(cmCls.getMethod("vanillaBytesSent").invoke(m));
                    long chunkPkts = 0, chunkBytes = 0;
                    for (Object pc : (java.util.List<?>) cmCls.getMethod("packets").invoke(m)) {
                        String t = String.valueOf(pc.getClass().getMethod("type").invoke(pc));
                        if (t.contains("MapChunk")) {
                            chunkPkts += ((Number) pc.getClass().getMethod("receivedPackets").invoke(pc)).longValue();
                            chunkBytes += ((Number) pc.getClass().getMethod("receivedBytes").invoke(pc)).longValue();
                        }
                    }
                    sb.append(" chunkPkts=").append(chunkPkts);
                    sb.append(" chunkBytes=").append(chunkBytes);
                    Object qs = cmCls.getMethod("quicStats").invoke(m);
                    if (qs != null) {
                        Class<?> qc = qs.getClass();
                        String[][] fields = {
                            {"rttUs", "rttMicros"}, {"minRttUs", "minRttMicros"}, {"cwnd", "congestionWindow"},
                            {"congEvents", "congestionEvents"}, {"sent", "sentPackets"}, {"lost", "lostPackets"},
                            {"lostBytes", "lostBytes"}, {"udpSent", "udpBytesSent"}, {"udpRecv", "udpBytesReceived"},
                            {"mtu", "mtu"}, {"resumptions", "resumptions"}, {"queued", "queuedBytes"},
                        };
                        for (String[] f : fields) {
                            sb.append(' ').append(f[0]).append('=').append(qc.getMethod(f[1]).invoke(qs));
                        }
                        sb.append(" recovering=").append(qc.getMethod("recovering").invoke(qs));
                    }
                    Object cs = cmCls.getMethod("chunkStats").invoke(m);
                    if (cs != null) {
                        Class<?> cc = cs.getClass();
                        sb.append(" csHits=").append(cc.getMethod("hits").invoke(cs));
                        sb.append(" csPersHits=").append(cc.getMethod("persistentHits").invoke(cs));
                        sb.append(" csSavedB=").append(cc.getMethod("savedBytes").invoke(cs));
                    }
                    out[0] = sb.toString();
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            return "OK " + out[0];
        }
        if (cmd.equals("STATUSLINES")) {
            final String[] out = new String[1];
            runMain(() -> {
                try {
                    Object list = Class.forName("dev.ascherslink.legacy.AschersLink")
                            .getMethod("statusLines").invoke(null);
                    StringBuilder sb = new StringBuilder();
                    for (Object o : (java.util.List<?>) list) {
                        if (sb.length() > 0) sb.append(" || ");
                        sb.append(String.valueOf(o));
                    }
                    out[0] = sb.toString();
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            return "OK " + out[0].replace('\n', ' ');
        }
        if (cmd.startsWith("EFFECTIVE ")) {
            String key = cmd.substring(10).trim();
            Object v = Class.forName("dev.ascherslink.legacy.config.AsConfig")
                    .getMethod("getEffectiveKeel", String.class).invoke(null, key);
            return "OK " + v;
        }
        if (cmd.startsWith("SETADV ")) {
            String[] p = cmd.split("\\s+", 4);
            boolean serverSide = Boolean.parseBoolean(p[1]);
            Class<?> cls = Class.forName("dev.ascherslink.legacy.config.AsConfig");
            cls.getMethod("setAdvanced", boolean.class, String.class, String.class)
                    .invoke(null, serverSide, p[2], p[3]);
            return "OK";
        }
        if (cmd.startsWith("RESETADV ")) {
            boolean serverSide = Boolean.parseBoolean(cmd.substring(9).trim());
            Class.forName("dev.ascherslink.legacy.config.AsConfig")
                    .getMethod("resetAdvanced", boolean.class).invoke(null, serverSide);
            return "OK";
        }
        if (cmd.equals("CLEAR_LINKMEM")) {
            Class.forName("dev.ascherslink.legacy.link.ConnectRegistry")
                    .getMethod("clearMemory").invoke(null);
            return "OK";
        }
        if (cmd.equals("REVIVE")) {
            for (int i = 0; i < 8; i++) {
                final boolean[] acted = new boolean[1];
                runMain(() -> {
                    if (mc().field_71462_r instanceof GuiGameOver) {
                        try { click(0); acted[0] = true; } catch (Exception ignored) {}
                    }
                });
                if (!acted[0]) break;
                Thread.sleep(600);
            }
            setFlyMain();
            return "OK";
        }
        if (cmd.equals("DISCONNECT")) {
            // Revive before leaving so server persists player alive rather than dead on GuiGameOver.
            if (mc().field_71462_r instanceof GuiGameOver) {
                runMain(() -> { try { click(0); } catch (Exception ignored) {} });
                Thread.sleep(1200);
            }
            runMain(() -> closeAllClientChannels());
            Thread.sleep(400);
            runMain(() -> {
                if (mc().field_71462_r instanceof GuiDisconnected || mc().field_71439_g != null) {
                    mc().func_71353_a(null, "");
                }
                mc().func_147108_a(null);
            });
            Thread.sleep(150);
            return "OK";
        }
        if (cmd.startsWith("LOADLIST ")) {
            String[] parts = cmd.substring(9).trim().split(" ", 3);
            final int tx = Integer.parseInt(parts[0]), tz = Integer.parseInt(parts[1]);
            final java.util.List<int[]> offs = new java.util.ArrayList<int[]>();
            if (parts.length >= 3 && !parts[2].isEmpty()) {
                for (String tok : parts[2].split(",")) {
                    String[] xy = tok.split(":");
                    offs.add(new int[]{Integer.parseInt(xy[0]), Integer.parseInt(xy[1])});
                }
            }
            final int[] out = new int[2];
            runMain(() -> {
                try {
                    net.minecraft.client.Minecraft mc = mc();
                    if (mc.field_71441_e == null) { out[0] = -1; out[1] = offs.size(); return; }
                    Field pf = Class.forName("net.minecraft.world.World").getDeclaredField("field_73020_y");
                    pf.setAccessible(true);
                    Object cpc = pf.get(mc.field_71441_e);
                    Method m = cpc.getClass().getMethod("func_73154_d", int.class, int.class);
                    m.setAccessible(true);
                    int loaded = 0;
                    for (int[] o : offs) {
                        Object c = m.invoke(cpc, tx + o[0], tz + o[1]);
                        if (c != null && !c.getClass().getName().contains("EmptyChunk")) loaded++;
                    }
                    out[0] = loaded;
                    out[1] = offs.size();
                } catch (Throwable t) { out[0] = -2; out[1] = offs.size(); }
            });
            return "OK done=" + out[0] + " of=" + out[1];
        }
        if (cmd.startsWith("LOAD249 ")) {
            String[] pp = cmd.substring(8).trim().split("\\s+");
            final int tx = Integer.parseInt(pp[0]), tz = Integer.parseInt(pp[1]);
            final int[] out = new int[4];
            runMain(() -> {
                try {
                    net.minecraft.client.Minecraft mc = mc();
                    if (mc.field_71441_e == null) { out[0] = -1; return; }
                    Field pf = Class.forName("net.minecraft.world.World").getDeclaredField("field_73020_y");
                    pf.setAccessible(true);
                    Object cpc = pf.get(mc.field_71441_e);
                    Method m = cpc.getClass().getMethod("func_73154_d", int.class, int.class);
                    m.setAccessible(true);
                    java.util.List<int[]> offs = offs249();
                    int loaded = 0;
                    for (int[] o : offs) {
                        Object c = m.invoke(cpc, tx + o[0], tz + o[1]);
                        if (c != null && !c.getClass().getName().contains("EmptyChunk")) loaded++;
                    }
                    out[0] = loaded;
                    out[1] = offs.size();
                } catch (Throwable t) { out[0] = -2; }
            });
            return "OK done=" + out[0] + " of=" + out[1];
        }
        if (cmd.equals("CHPIPE")) {
            return chPipe();
        }
        if (cmd.equals("SQUEUE")) {
            final int[] qn = {-1};
            runMain(() -> {
                try {
                    Object srv = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71276_C").invoke(null);
                    if (srv == null) return;
                    Object scm = srv.getClass().getMethod("func_71203_ab").invoke(srv);
                    Object sp = scm.getClass().getMethod("func_152612_a", String.class).invoke(scm, "ALTestClient1");
                    if (sp == null) { qn[0] = -2; return; }
                    Object fobj = sp.getClass().getField("field_71129_f").get(sp);
                    if (fobj instanceof List) qn[0] = ((List<?>) fobj).size();
                } catch (Exception e) { throw new RuntimeException(e); }
            });
            return "OK squeue=" + qn[0];
        }
        if (cmd.startsWith("CPUWATCH ")) {
            int secs = Integer.parseInt(cmd.substring(9).trim());
            return cpuWatch(secs);
        }
        if (cmd.startsWith("STALLWATCH ")) {
            int secs = Integer.parseInt(cmd.substring(11).trim());
            return stallWatch(secs);
        }
        if (cmd.equals("ENCBRACKET")) {
            StringBuilder sb = new StringBuilder("OK tc=").append(TimerPlugin.transformCallsTotal);
            synchronized (TimerPlugin.NS) {
                sb.append(" calls=");
                for (int i = 0; i < 10; i++) sb.append(TimerPlugin.CALLS[i]).append(',');
                sb.append(" ns=");
                for (int i = 0; i < 10; i++) sb.append(TimerPlugin.NS[i]).append(',');
            }
            sb.append(" tw=");
            for (int i = 0; i < 8; i++) sb.append(TimerPlugin.TRANSFORM_HITS[i]).append(',');
            long cpuNs = -1;
            java.lang.management.OperatingSystemMXBean osb = java.lang.management.ManagementFactory.getOperatingSystemMXBean();
            if (osb instanceof com.sun.management.OperatingSystemMXBean) cpuNs = ((com.sun.management.OperatingSystemMXBean) osb).getProcessCpuTime();
            sb.append(" procCpuNs=").append(cpuNs).append(" wallNs=").append(System.nanoTime());
            return sb.toString();
        }
        if (cmd.startsWith("CPUTRACE ")) {
            int secs = Integer.parseInt(cmd.substring(9).trim());
            java.lang.management.ThreadMXBean tmx = java.lang.management.ManagementFactory.getThreadMXBean();
            tmx.setThreadCpuTimeEnabled(true);
            java.lang.management.OperatingSystemMXBean osb = java.lang.management.ManagementFactory.getOperatingSystemMXBean();
            long proc0 = (osb instanceof com.sun.management.OperatingSystemMXBean)
                    ? ((com.sun.management.OperatingSystemMXBean) osb).getProcessCpuTime() : -1;
            long wall0 = System.nanoTime();
            java.util.Map<String, Long> catCpu = new java.util.TreeMap<>();
            java.util.Map<String, Long> otherLeafMs = new java.util.TreeMap<>();
            java.util.Map<String, Long> keelOtherMs = new java.util.TreeMap<>();
            long attributedTotal = 0;
            long endAt = System.currentTimeMillis() + secs * 1000L;
            while (System.currentTimeMillis() < endAt) {
                long[] ids = tmx.getAllThreadIds();
                long[] before = new long[ids.length];
                for (int i = 0; i < ids.length; i++) before[i] = tmx.getThreadCpuTime(ids[i]);
                try { Thread.sleep(50); } catch (InterruptedException ignored) {}
                java.util.Map<Thread, StackTraceElement[]> snap = Thread.getAllStackTraces();
                java.util.Map<Long, StackTraceElement[]> byId = new java.util.HashMap<>();
                for (java.util.Map.Entry<Thread, StackTraceElement[]> e : snap.entrySet()) {
                    byId.put(e.getKey().getId(), e.getValue());
                }
                for (int i = 0; i < ids.length; i++) {
                    long after = tmx.getThreadCpuTime(ids[i]);
                    if (before[i] < 0 || after < 0) continue;
                    long d = after - before[i];
                    if (d < 500_000L) continue; // ignore <0.5ms cpu in ~50ms interval
                    StackTraceElement[] st = byId.get(ids[i]);
                    if (st == null || st.length == 0) continue;
                    String cat = "other";
                    boolean isChunk = false, isJni = false, isDefl = false, isTick = false, pktSer = false, isKeel = false;
                    String leaf = st[0].getClassName() + "." + st[0].getMethodName();
                    for (StackTraceElement el : st) {
                        String cn = el.getClassName();
                        if (cn.contains("AnvilLayers") || cn.contains("DeltaCodec") || cn.contains("ChunkEncoder")
                                || cn.equals("dev.keel.netty.chunk.ChunkLayout") || cn.contains("ChunkDictionary")
                                || cn.contains("PaletteCodec")) {
                            isChunk = true;
                        }
                        if (cn.contains("NativeSession") || cn.contains("NativeBridge") || cn.contains("NativeGrid")
                                || cn.contains("LibDeflateBridge") || cn.contains("QuicConnection")) {
                            isJni = true;
                        }
                        if (cn.startsWith("dev.keel") || cn.startsWith("dev.ascherslink")) isKeel = true;
                        if (cn.equals("java.util.zip.Deflater") || cn.equals("java.util.zip.DeflaterOutputStream")) isDefl = true;
                        if (cn.equals("net.minecraft.server.MinecraftServer")) isTick = true;
                        if (cn.contains("NetworkManager") || cn.contains("MessageToByteEncoder")) pktSer = true;
                    }
                    if (isChunk) cat = "java_chunk_encode";
                    else if (isJni) cat = "keel_jni_native_or_libdeflate";
                    else if (isKeel) cat = "keel_java_other";
                    else if (isDefl) cat = "java_zlib_deflater";
                    else if (pktSer) cat = "mc_packet_serialize_other";
                    else if (isTick) cat = "server_thread_tick";
                    Long prev = catCpu.get(cat);
                    catCpu.put(cat, prev == null ? d : prev + d);
                    attributedTotal += d;
                    if (cat.equals("other") || cat.equals("keel_java_other")) {
                        String key = leaf.replace(' ', '_');
                        java.util.Map<String, Long> target = cat.equals("other") ? otherLeafMs : keelOtherMs;
                        Long pv = target.get(key);
                        target.put(key, (pv == null ? 0L : pv) + d);
                    }
                }
            }
            long wallNs = System.nanoTime() - wall0;
            long procNs = ((com.sun.management.OperatingSystemMXBean) osb).getProcessCpuTime() - proc0;
            StringBuilder sb = new StringBuilder("OK wallNs=").append(wallNs).append(" procCpuNs=").append(procNs)
                    .append(" attributedCpuNs=").append(attributedTotal)
                    .append(" coveragePct=").append(String.format(java.util.Locale.ROOT, "%.1f", 100.0 * attributedTotal / procNs));
            for (java.util.Map.Entry<String, Long> e : catCpu.entrySet()) {
                sb.append(' ').append(e.getKey()).append('=').append(String.format(java.util.Locale.ROOT, "%.2f", 100.0 * e.getValue() / procNs))
                        .append("_pct_").append(e.getValue() / 1000000L).append("ms");
            }
            StringBuilder ob = new StringBuilder();
            java.util.List<java.util.Map.Entry<String, Long>> ol = new java.util.ArrayList<>(otherLeafMs.entrySet());
            java.util.Collections.sort(ol, new java.util.Comparator<java.util.Map.Entry<String, Long>>() {
                public int compare(java.util.Map.Entry<String, Long> a, java.util.Map.Entry<String, Long> b) {
                    return Long.compare(b.getValue(), a.getValue());
                }
            });
            for (int i = 0; i < Math.min(8, ol.size()); i++) {
                ob.append(ol.get(i).getKey()).append(':').append(ol.get(i).getValue() / 1000000L).append("ms,");
            }
            StringBuilder kb = new StringBuilder();
            for (java.util.Map.Entry<String, Long> e : keelOtherMs.entrySet()) {
                kb.append(e.getKey()).append(':').append(e.getValue() / 1000000L).append("ms,");
            }
            return sb.append(" topOtherLeaves=[").append(ob).append("] keelOtherLeaves=[").append(kb).append("]").toString();
        }
        if (cmd.equals("HOSTENC")) {
            final String[] out = new String[1];
            runMain(() -> {
                long cpuNs = -1;
                try {
                    java.lang.management.OperatingSystemMXBean osb = java.lang.management.ManagementFactory.getOperatingSystemMXBean();
                    if (osb instanceof com.sun.management.OperatingSystemMXBean) {
                        cpuNs = ((com.sun.management.OperatingSystemMXBean) osb).getProcessCpuTime();
                    }
                    long tnsSum = 0, pkSum = 0, savedSum = 0;
                    int nSess = 0;
                    StringBuilder sessInfo = new StringBuilder();
                    Field sf = Class.forName("dev.keel.legacy.StreamTotals").getDeclaredField("servers");
                    sf.setAccessible(true);
                    Class<?> lpCls = Class.forName("dev.keel.legacy.LegacyPackets");
                    Field mf = lpCls.getDeclaredField("metrics");
                    mf.setAccessible(true);
                    Class<?> cmCls = Class.forName("dev.keel.netty.ConnectionMetrics");
                    for (Object lp : (java.util.Set<?>) sf.get(null)) {
                        Object m = mf.get(lp);
                        if (m == null || !(Boolean) cmCls.getMethod("isOpen").invoke(m)) continue;
                        nSess++;
                        Object cs = cmCls.getMethod("chunkStats").invoke(m);
                        long tns = 0, pk = 0;
                        if (cs != null) {
                            tns = ((Number) cs.getClass().getMethod("transformNanos").invoke(cs)).longValue();
                            pk = ((Number) cs.getClass().getMethod("packets").invoke(cs)).longValue();
                            tnsSum += tns;
                            pkSum += pk;
                            savedSum += ((Number) cs.getClass().getMethod("savedBytes").invoke(cs)).longValue();
                        }
                        String tr = String.valueOf(cmCls.getMethod("transport").invoke(m));
                        sessInfo.append(tr).append(':').append(tns).append('/').append(pk).append(';');
                    }
                    out[0] = "OK transformNs=" + tnsSum + " packets=" + pkSum + " savedB=" + savedSum
                            + " nSess=" + nSess + " sess=" + sessInfo + " procCpuNs=" + cpuNs + " wallNs=" + System.nanoTime();
                } catch (Throwable t) {
                    out[0] = "OK err=" + t + " procCpuNs=" + cpuNs + " wallNs=" + System.nanoTime();
                }
            });
            return out[0];
        }
        if (cmd.startsWith("SETVDV ")) {
            final int vd = Integer.parseInt(cmd.substring(7).trim());
            final int[] out = new int[1];
            runMain(() -> {
                try {
                    Object srv = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71276_C").invoke(null);
                    if (srv == null) { out[0] = -1; return; }
                    Object scm = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71203_ab").invoke(srv);
                    Class.forName("net.minecraft.server.management.ServerConfigurationManager")
                            .getMethod("func_152611_a", int.class).invoke(scm, vd);
                    out[0] = vd;
                } catch (Exception e) { out[0] = -2; }
            });
            return "OK vd=" + out[0];
        }
        if (cmd.startsWith("LOADEDR ")) {
            final int rad = Integer.parseInt(cmd.substring(8).trim());
            final int[] out = new int[2];
            runMain(() -> {
                try {
                    net.minecraft.client.Minecraft mc = mc();
                    if (mc.field_71441_e == null || mc.field_71439_g == null) { out[0] = -1; return; }
                    int pcx = (int) Math.floor(mc.field_71439_g.field_70165_t) >> 4;
                    int pcz = (int) Math.floor(mc.field_71439_g.field_70161_v) >> 4;
                    java.lang.reflect.Field pf = Class.forName("net.minecraft.world.World").getDeclaredField("field_73020_y");
                    pf.setAccessible(true);
                    Object cpc = pf.get(mc.field_71441_e);
                    java.lang.reflect.Method m = cpc.getClass().getMethod("func_73154_d", int.class, int.class);
                    m.setAccessible(true);
                    int loaded = 0;
                    for (int dx = -rad; dx <= rad; dx++) {
                        for (int dz = -rad; dz <= rad; dz++) {
                            Object ch = m.invoke(cpc, pcx + dx, pcz + dz);
                            if (ch != null && !ch.getClass().getName().equals("net.minecraft.world.chunk.EmptyChunk")) loaded++;
                        }
                    }
                    out[0] = loaded;
                } catch (Throwable t) { out[0] = -2; }
            });
            int want = (2 * rad + 1) * (2 * rad + 1);
            return "OK loaded=" + out[0] + " of=" + want;
        }
        if (cmd.equals("LOADED25")) {
            final int[] out = new int[2];
            runMain(() -> {
                try {
                    net.minecraft.client.Minecraft mc = mc();
                    if (mc.field_71441_e == null || mc.field_71439_g == null) { out[0] = -1; return; }
                    int pcx = (int) Math.floor(mc.field_71439_g.field_70165_t) >> 4;
                    int pcz = (int) Math.floor(mc.field_71439_g.field_70161_v) >> 4;
                    java.lang.reflect.Field pf = Class.forName("net.minecraft.world.World").getDeclaredField("field_73020_y");
                    pf.setAccessible(true);
                    Object cpc = pf.get(mc.field_71441_e);
                    java.lang.reflect.Method m = cpc.getClass().getMethod("func_73154_d", int.class, int.class);
                    m.setAccessible(true);
                    int loaded = 0;
                    for (int dx = -2; dx <= 2; dx++) {
                        for (int dz = -2; dz <= 2; dz++) {
                            Object ch = m.invoke(cpc, pcx + dx, pcz + dz);
                            if (ch != null && !ch.getClass().getName().equals("net.minecraft.world.chunk.EmptyChunk")) loaded++;
                        }
                    }
                    out[0] = loaded;
                } catch (Throwable t) { out[0] = -2; }
            });
            return "OK loaded=" + out[0] + " of=25";
        }
        if (cmd.equals("CLOSE")) {
            runMain(() -> mc().func_147108_a(null));
            Thread.sleep(200);
            return "OK";
        }
        return "ERR unknown command";
    }

    private String cpuWatch(int secs) throws Exception {
        final String[] report = new String[1];
        Thread t = new Thread(() -> {
            java.util.Map<String, Integer> counts = new java.util.TreeMap<>();
            java.util.Map<String, Integer> otherTop = new java.util.TreeMap<>();
            int totalKeel = 0;
            long end = System.currentTimeMillis() + secs * 1000L;
            while (System.currentTimeMillis() < end) {
                java.util.Map<Thread, StackTraceElement[]> all = Thread.getAllStackTraces();
                for (java.util.Map.Entry<Thread, StackTraceElement[]> en : all.entrySet()) {
                    if (en.getKey().getState() != Thread.State.RUNNABLE) continue;
                    StackTraceElement[] stE = en.getValue();
                    boolean hasKeel = false;
                    for (StackTraceElement el : stE) {
                        if (el.getClassName().startsWith("dev.keel.")) { hasKeel = true; break; }
                    }
                    if (!hasKeel) continue;
                    totalKeel++;
                    String cat = "keel_java_other";
                    for (StackTraceElement el : stE) {
                        String c = el.getClassName();
                        if (c.contains("AnvilLayers") || c.contains("DeltaCodec") || c.contains("ChunkEncoder")
                                || c.contains("PaletteCodec") || c.contains("TerrainHistory") || c.contains("ChunkLayout")) {
                            cat = "java_chunk_encode";
                            break;
                        }
                        if (c.contains("ChunkCache")) {
                            cat = "chunk_cache_java";
                        }
                        if (c.contains("NativeBridge")) {
                            if (!"chunk_cache_java".equals(cat)) cat = "jni_session_or_other";
                            break;
                        }
                    }
                    Integer prev = counts.get(cat);
                    counts.put(cat, prev == null ? 1 : prev + 1);
                    if ("keel_java_other".equals(cat) && stE.length > 0) {
                        String key = stE[0].getClassName() + "." + stE[0].getMethodName();
                        otherTop.put(key, otherTop.getOrDefault(key, 0) + 1);
                    }
                }
                try { Thread.sleep(25); } catch (InterruptedException ignored) { break; }
            }
            StringBuilder sb = new StringBuilder();
            sb.append("OK activeKeelSamples=").append(totalKeel);
            for (java.util.Map.Entry<String, Integer> e : counts.entrySet()) {
                double pct = totalKeel > 0 ? 100.0 * e.getValue() / totalKeel : 0.0;
                sb.append(' ').append(e.getKey()).append('=').append(e.getValue())
                        .append(String.format(java.util.Locale.ROOT, "(%.1f%%)", pct));
            }
            java.util.List<java.util.Map.Entry<String, Integer>> sorted = new java.util.ArrayList<>(otherTop.entrySet());
            sorted.sort((a, b) -> b.getValue() - a.getValue());
            sb.append(" | otherTop:");
            for (int i = 0; i < Math.min(5, sorted.size()); i++) {
                sb.append(' ').append(sorted.get(i).getKey()).append('=').append(sorted.get(i).getValue());
            }
            report[0] = sb.toString();
        }, "AL-CpuWatch");
        t.setDaemon(true);
        t.start();
        t.join((secs + 5) * 1000L);
        return report[0] != null ? report[0] : "ERR timeout";
    }

    private String stallWatch(int secs) throws Exception {
        Object srv = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71276_C").invoke(null);
        if (srv == null) return "ERR no server";
        Field fa = field(srv, "field_71311_j");
        fa.setAccessible(true);
        final long[] arr = (long[]) fa.get(srv);
        Thread sThread = null;
        for (Thread t : Thread.getAllStackTraces().keySet()) {
            if (t != null && "Server thread".equals(t.getName())) { sThread = t; break; }
        }
        final Thread st = sThread;
        final StringBuilder report = new StringBuilder();
        final int[] count = {0};
        final long[] maxMs = {0};
        Thread w = new Thread(() -> {
            try {
                long end = System.currentTimeMillis() + secs * 1000L;
                long prevSum = checksum(arr), sameSince = System.currentTimeMillis();
                boolean captured = false;
                String curInfo = "";
                long curStart = 0;
                while (System.currentTimeMillis() < end) {
                    Thread.sleep(150);
                    long s = checksum(arr);
                    long now = System.currentTimeMillis();
                    if (s != prevSum) {
                        if (captured) {
                            long dur = now - curStart;
                            count[0]++;
                            if (dur > maxMs[0]) maxMs[0] = dur;
                            if (report.length() < 14000) report.append(curInfo).append(" @dur=").append(dur).append("ms ;; ");
                        }
                        captured = false;
                        prevSum = s;
                        sameSince = now;
                    } else if (!captured && now - sameSince >= 700) {
                        captured = true;
                        curStart = now - (now - sameSince);
                        StackTraceElement[] stE = st != null ? st.getStackTrace() : new StackTraceElement[0];
                        StringBuilder sb = new StringBuilder();
                        sb.append("state=").append(st != null ? st.getState() : "?").append(" top=");
                        for (int i = 0; i < Math.min(14, stE.length); i++) {
                            if (i > 0) sb.append('>');
                            sb.append(stE[i].getClassName()).append('.').append(stE[i].getMethodName());
                        }
                        curInfo = sb.toString().replace(' ', '_');
                    }
                }
            } catch (Throwable ignored) {}
        }, "AL-StallWatch");
        w.setDaemon(true);
        w.start();
        w.join((secs + 5) * 1000L);
        return "OK count=" + count[0] + " maxMs=" + maxMs[0] + " :: " + report;
    }

    private static long checksum(long[] a) {
        long s = 0;
        for (long v : a) s += v * 31 + (v >>> 32);
        return s;
    }

    private static Thread findThreadById(long tid) {
        for (Thread t : Thread.getAllStackTraces().keySet()) {
            if (t.getId() == tid) return t;
        }
        return null;
    }

    private void closeAllClientChannels() {
        // Close the actual Keel transport channel + QuicChannel bound to current client metrics (works on baseline Keel too).
        try {
            Field cf = Class.forName("dev.keel.legacy.StreamTotals").getDeclaredField("client");
            cf.setAccessible(true);
            Object m = cf.get(null);
            if (m != null) {
                Field f = m.getClass().getDeclaredField("channel");
                f.setAccessible(true);
                Object ch = f.get(m);
                if (ch instanceof io.netty.channel.Channel) ((io.netty.channel.Channel) ch).close();
                Object q = m.getClass().getMethod("quic").invoke(m);
                if (q instanceof io.netty.channel.Channel) ((io.netty.channel.Channel) q).close();
                else if (q != null) { try { q.getClass().getMethod("close").invoke(q); } catch (Throwable ignored) {} }
            }
        } catch (Throwable ignored) {}
        try {
            Class.forName("dev.ascherslink.legacy.hook.AutoReconnect")
                    .getMethod("markUserCancel").invoke(null);
            Class.forName("dev.ascherslink.legacy.config.AsConfig")
                    .getMethod("setAutoReconnect", boolean.class).invoke(null, false);
        } catch (Throwable ignored) {}
        // Close every open client channel tracked by AschersLink (also catches leaked fallback pairs).
        try {
            Field cf = Class.forName("dev.ascherslink.legacy.AschersLink").getDeclaredField("CHANNELS");
            cf.setAccessible(true);
            for (Object r : (List<?>) cf.get(null)) {
                Object ch = ((java.lang.ref.WeakReference<?>) r).get();
                if (ch instanceof io.netty.channel.Channel && ((io.netty.channel.Channel) ch).isOpen()) {
                    ((io.netty.channel.Channel) ch).close();
                }
            }
        } catch (Throwable ignored) {}
        // Close NetworkManager's Netty channel directly as well.
        try {
            Object nm = field(mc(), "field_71453_ak").get(mc());
            if (nm != null) {
                for (Class<?> c = nm.getClass(); c != null; c = c.getSuperclass()) {
                    for (Field f : c.getDeclaredFields()) {
                        if (f.getType() == io.netty.channel.Channel.class) {
                            f.setAccessible(true);
                            Object v = f.get(nm);
                            if (v != null) ((io.netty.channel.Channel) v).close();
                        }
                    }
                }
            }
        } catch (Throwable ignored) {}
        mc().func_71353_a(null, "");
        mc().func_147108_a(null);
    }

    private Object findClientNetworkManager() {
        try {
            Object nm = field(mc(), "field_71453_ak").get(mc());
            if (nm != null) return nm;
            Object player = mc().field_71439_g;
            if (player == null) return null;
            for (Class<?> c = player.getClass(); c != null; c = c.getSuperclass()) {
                for (Field ff : c.getDeclaredFields()) {
                    ff.setAccessible(true);
                    Object v = ff.get(player);
                    if (v != null && v.getClass().getName().startsWith("net.minecraft.network.NetHandlerPlayClient")) {
                        for (Class<?> c2 = v.getClass(); c2 != null; c2 = c2.getSuperclass()) {
                            for (Field f2 : c2.getDeclaredFields()) {
                                if (f2.getType().getName().equals("net.minecraft.network.NetworkManager")) {
                                    f2.setAccessible(true);
                                    return f2.get(v);
                                }
                            }
                        }
                    }
                }
            }
        } catch (Throwable ignored) {}
        return null;
    }

    private void setFlyMain() throws Exception {
        runMain(() -> {
            try {
                java.util.List<Object> targets = new java.util.ArrayList<>();
                if (mc().field_71439_g != null) targets.add(mc().field_71439_g);
                Object srv = Class.forName("net.minecraft.server.MinecraftServer").getMethod("func_71276_C").invoke(null);
                if (srv != null) {
                    Object scm = srv.getClass().getMethod("func_71203_ab").invoke(srv);
                    Object sp = scm.getClass().getMethod("func_152612_a", String.class).invoke(scm, "ALTestClient1");
                    if (sp != null) targets.add(sp);
                }
                Class<?> capCls = Class.forName("net.minecraft.entity.player.PlayerCapabilities");
                for (Object p : targets) {
                    Object cap = p.getClass().getField("field_71075_bZ").get(p);
                    capCls.getField("field_75100_b").setBoolean(cap, true);
                    capCls.getField("field_75101_c").setBoolean(cap, true);
                    capCls.getField("field_75098_d").setBoolean(cap, true);
                }
            } catch (Exception e) { throw new RuntimeException(e); }
        });
    }

    private static final java.util.concurrent.atomic.AtomicLong SRV_OUT_S26 = new java.util.concurrent.atomic.AtomicLong();
    private static final java.util.concurrent.atomic.AtomicLong SRV_OUT_S21 = new java.util.concurrent.atomic.AtomicLong();
    private static final java.util.concurrent.atomic.AtomicLong SRV_OUT_ALL = new java.util.concurrent.atomic.AtomicLong();
    private static final java.util.concurrent.atomic.AtomicLong CLI_IN_S26 = new java.util.concurrent.atomic.AtomicLong();
    private static final java.util.concurrent.atomic.AtomicLong CLI_IN_S21 = new java.util.concurrent.atomic.AtomicLong();
    private static final java.util.concurrent.atomic.AtomicLong CLI_IN_ALL = new java.util.concurrent.atomic.AtomicLong();

    private static boolean isS26(Object m) {
        if (m == null) return false;
        String n = m.getClass().getName();
        return n.equals("gz") || n.endsWith(".gz") || n.endsWith("S26PacketMapChunkBulk");
    }
    private static boolean isS21(Object m) {
        if (m == null) return false;
        String n = m.getClass().getName();
        return n.equals("gx") || n.endsWith(".gx") || n.endsWith("S21PacketChunkData");
    }
    private static Object findFieldByType(Object obj, Class<?> type) throws Exception {
        Class<?> c = obj.getClass();
        while (c != null) {
            for (Field f : c.getDeclaredFields()) {
                if (type.isAssignableFrom(f.getType())) {
                    f.setAccessible(true);
                    Object v = f.get(obj);
                    if (v != null) return v;
                }
            }
            c = c.getSuperclass();
        }
        return null;
    }
    private static io.netty.channel.Channel nettyChannelOfNm(Object nm) throws Exception {
        return (io.netty.channel.Channel) findFieldByType(nm, io.netty.channel.Channel.class);
    }
    private static void installSrvOutHook(io.netty.channel.Channel ch) {
        if (ch == null || ch.pipeline().get("alSrvOutCnt") != null) return;
        ch.pipeline().addFirst("alSrvOutCnt", new io.netty.channel.ChannelOutboundHandlerAdapter() {
            @Override public void write(io.netty.channel.ChannelHandlerContext ctx, Object msg, io.netty.channel.ChannelPromise p) throws Exception {
                SRV_OUT_ALL.incrementAndGet();
                if (isS26(msg)) SRV_OUT_S26.incrementAndGet();
                else if (isS21(msg)) SRV_OUT_S21.incrementAndGet();
                super.write(ctx, msg, p);
            }
        });
    }
    private static void installCliInHook(io.netty.channel.Channel ch, Object nm) {
        if (ch == null) return;
        if (ch.pipeline().get("alCliInCnt") != null) return;
        String before = null;
        for (java.util.Map.Entry<String, io.netty.channel.ChannelHandler> en : ch.pipeline()) {
            if (en.getValue() != null && en.getValue().getClass().getName().contains("NetworkManager")) {
                before = en.getKey(); break;
            }
        }
        io.netty.channel.ChannelInboundHandlerAdapter h = new io.netty.channel.ChannelInboundHandlerAdapter() {
            @Override public void channelRead(io.netty.channel.ChannelHandlerContext ctx, Object msg) throws Exception {
                CLI_IN_ALL.incrementAndGet();
                if (isS26(msg)) CLI_IN_S26.incrementAndGet();
                else if (isS21(msg)) CLI_IN_S21.incrementAndGet();
                super.channelRead(ctx, msg);
            }
        };
        if (before != null) ch.pipeline().addBefore(before, "alCliInCnt", h);
        else ch.pipeline().addLast("alCliInCnt", h);
    }
    private static java.util.List<int[]> offs249() {
        java.util.List<int[]> all = new java.util.ArrayList<int[]>();
        for (int dx = -8; dx <= 8; dx++) for (int dz = -8; dz <= 8; dz++) all.add(new int[]{dx, dz});
        java.util.Collections.sort(all, new java.util.Comparator<int[]>() {
            public int compare(int[] a, int[] b) {
                int da = a[0] * a[0] + a[1] * a[1], db = b[0] * b[0] + b[1] * b[1];
                if (da != db) return da - db;
                if (a[0] != b[0]) return a[0] - b[0];
                return a[1] - b[1];
            }
        });
        return all.subList(0, 249);
    }

    private static io.netty.channel.Channel channelOfNm(net.minecraft.network.NetworkManager nm) throws Exception {
        if (nm == null) return null;
        Field f = net.minecraft.network.NetworkManager.class.getDeclaredField("field_150746_k");
        f.setAccessible(true);
        return (io.netty.channel.Channel) f.get(nm);
    }

    private String chPipe() throws Exception {
        StringBuilder sb = new StringBuilder("OK ");
        try {
            net.minecraft.server.MinecraftServer srv = net.minecraft.server.MinecraftServer.func_71276_C();
            if (srv != null) {
                net.minecraft.entity.player.EntityPlayerMP sp = srv.func_71203_ab().func_152612_a("ALTestClient1");
                if (sp == null) {
                    sb.append("srvOnline=0 sq=-1 srvOutS26=-1 srvOutS21=-1 srvOutAll=-1 srvCx=-1 srvCz=-1 ");
                } else {
                    int pcx = (int) Math.floor(sp.field_70165_t) >> 4;
                    int pcz = (int) Math.floor(sp.field_70161_v) >> 4;
                    int qn = sp.field_71129_f != null ? sp.field_71129_f.size() : -1;
                    net.minecraft.network.NetworkManager nm = sp.field_71135_a != null ? sp.field_71135_a.field_147371_a : null;
                    io.netty.channel.Channel ch = channelOfNm(nm);
                    installSrvOutHook(ch);
                    int hk = ch != null && ch.pipeline().get("alSrvOutCnt") != null ? 1 : 0;
                    sb.append("srvOnline=1 srvCx=").append(pcx).append(" srvCz=").append(pcz).append(" sq=").append(qn)
                      .append(" srvHook=").append(hk)
                      .append(" srvOutAll=").append(SRV_OUT_ALL.get())
                      .append(" srvOutS26=").append(SRV_OUT_S26.get())
                      .append(" srvOutS21=").append(SRV_OUT_S21.get()).append(' ');
                }
            }
        } catch (Throwable t) {
            sb.append("srvErr=").append(t.getClass().getSimpleName()).append(' ');
        }
        final String[] cOut = {"world=-9"};
        runMain(() -> {
            try {
                net.minecraft.client.Minecraft mc = mc();
                if (mc.field_71441_e == null || mc.field_71439_g == null) { cOut[0] = "world=0 loaded=-1 cliCx=-1 cliCz=-1 cliInS26=-1 cliInS21=-1 cliInAll=-1 cliHook=0"; return; }
                int pcx = (int) Math.floor(mc.field_71439_g.field_70165_t) >> 4;
                int pcz = (int) Math.floor(mc.field_71439_g.field_70161_v) >> 4;
                net.minecraft.network.NetworkManager nm = mc.func_147114_u().func_147298_b();
                io.netty.channel.Channel ch = channelOfNm(nm);
                installCliInHook(ch, nm);
                int hk = ch != null && ch.pipeline().get("alCliInCnt") != null ? 1 : 0;
                Field pf = Class.forName("net.minecraft.world.World").getDeclaredField("field_73020_y");
                pf.setAccessible(true);
                Object cpc = pf.get(mc.field_71441_e);
                Method m = cpc.getClass().getMethod("func_73154_d", int.class, int.class);
                m.setAccessible(true);
                int loaded = 0;
                for (int dx = -5; dx <= 5; dx++) for (int dz = -5; dz <= 5; dz++) {
                    Object c = m.invoke(cpc, pcx + dx, pcz + dz);
                    if (c != null && !c.getClass().getName().contains("EmptyChunk")) loaded++;
                }
                cOut[0] = "world=1 cliCx=" + pcx + " cliCz=" + pcz + " loaded=" + loaded + " cliHook=" + hk
                        + " cliInAll=" + CLI_IN_ALL.get() + " cliInS26=" + CLI_IN_S26.get() + " cliInS21=" + CLI_IN_S21.get();
            } catch (Throwable t) {
                cOut[0] = "cliErr=" + t.getClass().getSimpleName();
            }
        });
        sb.append(cOut[0]);
        return sb.toString();
    }

    private Minecraft mc() { return Minecraft.func_71410_x(); }

    private void runMain(Runnable r) throws Exception {
        Future<?> f = mc().func_152344_a(r);
        try {
            f.get(20, java.util.concurrent.TimeUnit.SECONDS);
        } catch (Exception e) {
            Throwable c = e.getCause();
            if (c instanceof Exception) throw (Exception) c;
            throw new RuntimeException(c != null ? c : e);
        }
    }

    private void open(String kind) throws Exception {
        GuiScreen cur = mc().field_71462_r;
        switch (kind) {
            case "SHARE": mc().func_147108_a(new GuiShareToLan(cur)); break;
            case "OPTIONS": mc().func_147108_a(new GuiOptions(cur, mc().field_71474_y)); break;
            case "ADDSERVER": mc().func_147108_a(new GuiScreenAddServer(cur, new ServerData("Probe", "127.0.0.1:25565"))); break;
            case "SERVERLIST": mc().func_147108_a(new GuiScreenServerList(cur, new ServerData("Probe", "127.0.0.1:25565"))); break;
            case "COMMON": mc().func_147108_a((GuiScreen) Class.forName("dev.ascherslink.legacy.gui.GuiNetCommon").getConstructor(GuiScreen.class).newInstance(cur)); break;
            case "ADV": mc().func_147108_a((GuiScreen) Class.forName("dev.ascherslink.legacy.gui.GuiNetAdvanced").getConstructor(GuiScreen.class).newInstance(cur)); break;
            case "MAIN": mc().func_147108_a(null); break;
            default: throw new IllegalArgumentException("unknown screen " + kind);
        }
    }

    private void click(int id) throws Exception {
        GuiScreen g = mc().field_71462_r;
        if (g == null) throw new IllegalStateException("no current screen");
        List<?> list = (List<?>) field(g, "field_146292_n").get(g);
        for (Object o : list) {
            GuiButton b = (GuiButton) o;
            if (b.field_146127_k == id) {
                Method m = GuiScreen.class.getDeclaredMethod("func_146284_a", GuiButton.class);
                m.setAccessible(true);
                m.invoke(g, b);
                return;
            }
        }
        throw new IllegalStateException("button id " + id + " not found");
    }

    private static Field widthField() throws Exception {
        Field f = GuiButton.class.getDeclaredField("field_146120_f");
        f.setAccessible(true);
        return f;
    }

    private Field field(Object o, String name) throws Exception {
        Class<?> c = o.getClass();
        while (c != null) {
            try { Field f = c.getDeclaredField(name); f.setAccessible(true); return f; }
            catch (NoSuchFieldException e) { c = c.getSuperclass(); }
        }
        return mc().getClass().getField(name);
    }

    private String screenInfo() throws Exception {
        GuiScreen g = mc().field_71462_r;
        if (g == null) return "screen=null";
        StringBuilder sb = new StringBuilder();
        sb.append("screen=").append(g.getClass().getSimpleName());
        List<?> list = (List<?>) field(g, "field_146292_n").get(g);
        Field wF = widthField();
        for (Object o : list) {
            GuiButton b = (GuiButton) o;
            sb.append(" [").append(b.field_146127_k).append("@").append(b.field_146128_h).append(",")
                    .append(b.field_146129_i).append(",").append(wF.getInt(b)).append(",")
                    .append(b.field_146124_l ? 1 : 0).append("]").append(b.field_146126_j);
        }
        return sb.toString();
    }
}
