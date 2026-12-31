package dev.alprobe;

import net.minecraft.launchwrapper.IClassTransformer;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

public class AlPingTransformer implements IClassTransformer {
    @Override
    public byte[] transform(String name, String transformedName, byte[] basicClass) {
        if (basicClass == null) return null;
        String n = transformedName != null ? transformedName : name;
        if (!"net.minecraft.network.NetHandlerPlayServer".equals(n)) return basicClass;
        try {
            ClassReader cr = new ClassReader(basicClass);
            ClassWriter cw = new ClassWriter(cr, 0);
            final boolean[] done = {false};
            ClassVisitor cv = new ClassVisitor(Opcodes.ASM5, cw) {
                @Override
                public MethodVisitor visitMethod(int access, String mname, String mdesc, String sig, String[] ex) {
                    MethodVisitor mv = super.visitMethod(access, mname, mdesc, sig, ex);
                    if (("func_147353_a".equals(mname) || "a".equals(mname))
                            && "(Lnet/minecraft/network/play/client/C00PacketKeepAlive;)V".equals(mdesc)) {
                        return new MethodVisitor(Opcodes.ASM5, mv) {
                            @Override
                            public void visitCode() {
                                super.visitCode();
                                mv.visitVarInsn(Opcodes.ALOAD, 1);
                                mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL,
                                        "net/minecraft/network/play/client/C00PacketKeepAlive",
                                        "func_149460_c", "()I", false);
                                mv.visitMethodInsn(Opcodes.INVOKESTATIC,
                                        "dev/alprobe/AlPingTracker", "record", "(I)V", false);
                                AlPingTracker.transformHits++;
                            }
                        };
                    }
                    return mv;
                }
            };
            cr.accept(cv, 0);
            return cw.toByteArray();
        } catch (Throwable t) {
            return basicClass;
        }
    }
}
