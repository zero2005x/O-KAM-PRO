import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;

public class DumpRiscv extends GhidraScript {
    @Override
    public void run() throws Exception {
        FunctionManager fm = currentProgram.getFunctionManager();
        int n = 0;
        for (Function f : fm.getFunctions(true)) {
            println(String.format("FUNC %s %s %d", f.getEntryPoint(), f.getName(), f.getBody().getNumAddresses()));
            n++;
            if (n >= 10000) break;
        }
        println("TOTAL " + n);
    }
}
