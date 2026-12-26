import vn.pipeline.Annotation;
import vn.pipeline.VnCoreNLP;
import java.io.*;
import java.util.Base64;
import static java.nio.charset.StandardCharsets.UTF_8;

public final class Segment {
    public static void main(String[] args) throws Exception {
        PrintStream channel=System.out;
        System.setOut(System.err);
        VnCoreNLP model=new VnCoreNLP(new String[]{"wseg"});
        BufferedReader lines=new BufferedReader(new InputStreamReader(System.in,UTF_8));
        for (String line; (line=lines.readLine())!=null; ) {
            String input=new String(Base64.getDecoder().decode(line),UTF_8);
            Annotation document=new Annotation(input);
            model.annotate(document);
            String output=document.getSentences().stream()
                .map(s -> s.getWordSegmentedSentence().trim())
                .collect(java.util.stream.Collectors.joining(" "));
            if (output.indexOf('\t')>=0) throw new IOException("Tagged data rejected");
            if (output==null || output.isBlank()) throw new IOException("Empty output");
            channel.println(Base64.getEncoder().encodeToString(output.getBytes(UTF_8)));
        }
    }
}
