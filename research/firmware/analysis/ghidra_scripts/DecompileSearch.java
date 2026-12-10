import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import java.io.*;

public class DecompileSearch extends GhidraScript {
    @Override
    public void run() throws Exception {
        File outFile = new File("/home/kali/O-KAM-PRO/research/firmware/analysis/ghidra_decomp.txt");
        PrintWriter out = new PrintWriter(new FileWriter(outFile));
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        FunctionManager fm = currentProgram.getFunctionManager();
        int n = 0;
        for (Function f : fm.getFunctions(true)) {
            DecompileResults res = ifc.decompileFunction(f, 60, monitor);
            if (!res.decompileCompleted()) continue;
            String c = res.getDecompiledFunction().getC();
            if (c.contains("cmd_") || c.contains("sdio") || c.contains("wakeup")
                    || c.contains("version") || c.contains("crc") || c.contains("upgrade")) {
                out.printf("===== %s %s =====%n", f.getEntryPoint(), f.getName());
                out.println(c);
                n++;
            }
        }
        out.printf("DECOMP_MATCHES %d%n", n);
        out.close();
        println("wrote " + outFile + " matches=" + n);
    }
}
