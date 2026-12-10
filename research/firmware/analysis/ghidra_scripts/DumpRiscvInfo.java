import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceManager;
import java.io.*;

public class DumpRiscvInfo extends GhidraScript {
    @Override
    public void run() throws Exception {
        File outFile = new File("/home/kali/O-KAM-PRO/research/firmware/analysis/ghidra_dump.txt");
        PrintWriter out = new PrintWriter(new FileWriter(outFile));
        FunctionManager fm = currentProgram.getFunctionManager();
        int nf = 0;
        for (Function f : fm.getFunctions(true)) {
            out.printf("FUNC %s %s %d%n", f.getEntryPoint(), f.getName(), f.getBody().getNumAddresses());
            nf++;
        }
        out.printf("FUNC_TOTAL %d%n", nf);
        ReferenceManager rm = currentProgram.getReferenceManager();
        DataIterator di = currentProgram.getListing().getDefinedData(true);
        int ns = 0;
        while (di.hasNext()) {
            Data d = di.next();
            Object v = d.getValue();
            if (!(v instanceof String)) continue;
            String s = (String) v;
            String l = s.toLowerCase();
            if (!(l.contains("cmd_") || l.contains("sdio") || l.contains("hcc")
                    || l.contains("upgrade") || l.contains("crc") || l.contains("flash")
                    || l.contains("ota") || l.contains("wifi") || l.contains("partition")
                    || l.contains("version") || l.contains("wakeup"))) continue;
            out.printf("STR %s len=%d %s%n", d.getAddress(), s.length(),
                    s.replace("\n", "\\n").replace("\r", "\\r"));
            for (Reference r : rm.getReferencesTo(d.getAddress())) {
                Function f = fm.getFunctionContaining(r.getFromAddress());
                out.printf("  XREF %s %s%n", r.getFromAddress(), f == null ? "?" : f.getName());
            }
            ns++;
        }
        out.printf("STR_TOTAL %d%n", ns);
        out.close();
        println("wrote " + outFile + " functions=" + nf + " strings=" + ns);
    }
}
