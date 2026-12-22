package lab;

import com.mybatisflex.annotation.Id;
import com.mybatisflex.annotation.Table;
import com.mybatisflex.core.BaseMapper;
import com.mybatisflex.core.MybatisFlexBootstrap;
import com.mybatisflex.core.util.UpdateEntity;
import java.sql.SQLException;
import java.util.List;
import org.h2.jdbcx.JdbcDataSource;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

public class WriteTest {
    @Table("sample_item")
    public static class Item {
        @Id
        private Long id;
        private String note;
        private String label;

        public Long getId() { return id; }
        public void setId(Long id) { this.id = id; }
        public String getNote() { return note; }
        public void setNote(String note) { this.note = note; }
        public String getLabel() { return label; }
        public void setLabel(String label) { this.label = label; }
    }

    public interface Items extends BaseMapper<Item> {}

    private static final JdbcDataSource DATA = new JdbcDataSource();
    private static Items mapper;

    @BeforeAll
    static void setup() throws SQLException {
        DATA.setURL("jdbc:h2:mem:lab;DB_CLOSE_DELAY=-1;MODE=MySQL");
        try (var connection = DATA.getConnection(); var st = connection.createStatement()) {
            st.execute("create table sample_item(id bigint primary key, note varchar(40) default 'fallback', label varchar(40))");
            st.execute("insert into sample_item values(1,'seed','a'),(2,'seed','a'),(3,'seed','a')");
        }
        mapper = new MybatisFlexBootstrap().setDataSource(DATA).addMapper(Items.class)
            .start().getMapper(Items.class);
    }

    private String storedNote(int id) throws SQLException {
        try (var c = DATA.getConnection();
             var statement = c.prepareStatement("select note from sample_item where id = ?")) {
            statement.setInt(1, id);
            try (var rows = statement.executeQuery()) {
                assertTrue(rows.next());
                return rows.getString(1);
            }
        }
    }

    private Item item(long id, String note) {
        var row = new Item();
        row.setId(id);
        row.setNote(note);
        row.setLabel("b");
        return row;
    }

    @Test
    void normal() throws SQLException {
        assertEquals(1, mapper.update(item(1, null)));
        assertEquals("seed", storedNote(1));
    }

    @Test
    void omitted() throws SQLException {
        var row = UpdateEntity.of(Item.class, 2L);
        row.setLabel("b");
        assertEquals(1, mapper.update(row));
        assertEquals("seed", storedNote(2));
    }

    @Test
    void clear() throws SQLException {
        var row = UpdateEntity.of(Item.class, 3L);
        row.setLabel("b");
        row.setNote(null);
        assertEquals(1, mapper.update(row));
        assertNull(storedNote(3));
    }

    @Test
    void inserts() throws SQLException {
        mapper.insert(item(4, null));
        mapper.insertSelective(item(5, null));
        assertNull(storedNote(4));
        assertEquals("fallback", storedNote(5));
    }

    @Test
    void batch() throws SQLException {
        mapper.insertBatch(List.of(item(6, null), item(7, "second")));
        assertNull(storedNote(6));
        assertEquals("second", storedNote(7));
    }
}
