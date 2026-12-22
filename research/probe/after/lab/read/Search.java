package lab.read;

import lab.access.ItemReader;

public class Search {
    public String load() {
        return new ItemReader().fetch();
    }
}
